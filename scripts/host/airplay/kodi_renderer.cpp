// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 alex-mextner
// A private, lazy H264-copy/AAC-LC transport. No display/audio sink or log control.
#include "kodi_renderer.h"
#include "kodi_uri_policy.h"
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <thread>
#include <poll.h>
#include <sys/eventfd.h>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <vector>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <gst/gst.h>
#include <gst/app/gstappsrc.h>
#include <gst/app/gstappsink.h>
#include <gst/base/gstaggregator.h>

namespace {
const size_t KODI_MAX_INPUT_BYTES = 2 * 1024 * 1024;
const size_t KODI_MAX_TS_PAYLOAD = 320 * 188;
const size_t KODI_MAX_PARAMETER_SET = 65536;
const unsigned int KODI_MAX_PIPELINE_RECOVERIES = 2;
const unsigned int KODI_IPC_WRITE_TIMEOUT_MS = 2000;
const int KODI_IPC_POLL_MS = 100;
// Host activation allows 120s; retain the clip through Kodi's first GET.
const unsigned int KODI_SUBSCRIBER_TIMEOUT_SECONDS = 150;
std::mutex state_lock;
std::mutex transport_lock;
int transport_fd = -1;

struct FlvStamp {
    gint64 pts_ms, dts_ms;
    size_t bytes;
};

struct Output {
    uint64_t session = 0;
    std::atomic<unsigned char> audio_ct {0};
    std::atomic<bool> keyframe {false};
    std::atomic<bool> paused {false};
    std::atomic<bool> failed {false};
    std::atomic<bool> ipc_backpressure_reported {false}, input_failure_reported {false};
    // Socket writes are serialized; the active URI worker observes lifecycle.
    std::atomic<bool> started {false}, ended {false}, end_sent {false};
    std::atomic<bool> cancelled {false}, eos {false}, ready {false};
    std::atomic<bool> priming {false}, skip_preroll {false}, subscribed {false};
    bool hls = false, flv = false;
    std::atomic<bool> bootstrap_ready {false};
    std::mutex flv_lock;
    std::deque<FlvStamp> flv_video, flv_audio;
    bool flv_header = false, flv_origin_set = false;
    gint64 flv_origin_ms = 0;
    guint32 flv_last_dts = 0;
    int wake_fd = -1;
    GstElement *pipeline = nullptr;  // borrowed until streaming threads stop
    GstElement *mux = nullptr;
    std::mutex branch_lock, control_lock;
    bool video_linked = false, audio_linked = false;
    int pmt_pid = -1, video_pid = -1;
    double start_position = 0;
    std::vector<unsigned char> bootstrap;
    ~Output() { if (wake_fd >= 0) close(wake_fd); }
};

void wake_output(Output *out);

struct Media {
    GstElement *pipeline = nullptr;
    GstElement *video = nullptr;
    GstElement *audio = nullptr;
    GstElement *sink = nullptr;
    GstBus *bus = nullptr;
    GstElement *uri_source = nullptr;
    std::thread uri_worker;
    std::unique_ptr<Output> output;
    uint64_t origin = 0;
    uint64_t last_video = 0;
    uint64_t last_audio = 0;
    bool first_audio = true;
};

Media media;
bool use_framed_flv = false;
bool video_allowed = false;
bool waiting_keyframe = true;
bool paused = false;
unsigned char audio_ct = 0;
unsigned short audio_samples = 0;
unsigned int pipeline_failures = 0;
std::vector<unsigned char> sps, pps;
std::string hls_uri;
bool hls_terminal = false;
bool retired_uri = false;
uint64_t retired_uri_session = 0;

bool private_socket(const char *path) {
    struct stat info {};
    if (lstat(path, &info) != 0 || !S_ISSOCK(info.st_mode)) return false;
    return info.st_uid == getuid() && (info.st_mode & 0077) == 0;
}

void close_transport() {
    if (transport_fd < 0) return;
    shutdown(transport_fd, SHUT_RDWR);
    close(transport_fd);
    transport_fd = -1;
}

bool transport_available() {
    std::lock_guard<std::mutex> guard(transport_lock);
    return transport_fd >= 0;
}

bool allow_pipeline_recovery() {
    if (++pipeline_failures <= KODI_MAX_PIPELINE_RECOVERIES) return true;
    // This physical sender has exhausted its recovery budget. Closing the
    // private transport lets the supervised receiver restart with backoff.
    std::lock_guard<std::mutex> guard(transport_lock);
    close_transport();
    g_printerr("Kodi media recovery budget exhausted\n");
    return false;
}

using IpcDeadline = std::chrono::steady_clock::time_point;

long long ipc_elapsed_ms(const IpcDeadline &started) {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - started).count();
}

struct IpcWrite {
    Output *out;
    const char *tag;
    size_t length;
    IpcDeadline deadline, started;
    int error = 0;
    bool reported = false;

    IpcWrite(Output *owner, const char *kind, size_t size, const IpcDeadline &expires)
        : out(owner), tag(kind), length(size), deadline(expires),
          started(std::chrono::steady_clock::now()) {}
};

bool ipc_failure(const IpcWrite &write, const char *reason, int error) {
    if (write.out && write.out->cancelled) return false;
    g_printerr("stage=kodi_ipc_failure reason=%s packet=%s errno=%d bytes=%zu elapsed_ms=%lld\n",
               reason, write.tag, error, write.length, ipc_elapsed_ms(write.started));
    close_transport();
    return false;
}

int ipc_wait_writable(const IpcDeadline &deadline) {
    const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
        deadline - std::chrono::steady_clock::now()).count();
    if (remaining <= 0) return ETIMEDOUT;
    pollfd writable {transport_fd, POLLOUT, 0};
    const int ready = poll(&writable, 1,
        static_cast<int>(std::min<int64_t>(remaining, KODI_IPC_POLL_MS)));
    if (ready < 0) return errno == EINTR ? 0 : errno;
    if (writable.revents & POLLNVAL) return EBADF;
    if (writable.revents & (POLLERR | POLLHUP)) return EPIPE;
    return 0;
}

void ipc_report_backpressure(IpcWrite &write) {
    if (write.out && write.out->ipc_backpressure_reported.exchange(true)) return;
    write.reported = true;
    g_printerr("stage=kodi_ipc_backpressure packet=%s errno=%d bytes=%zu\n",
               write.tag, write.error, write.length);
}

bool ipc_retry(IpcWrite &write) {
    if (write.error == EINTR) return true;
    if (write.error != EAGAIN && write.error != EWOULDBLOCK)
        return ipc_failure(write, "send_error", write.error);
    ipc_report_backpressure(write);
    const int waited = ipc_wait_writable(write.deadline);
    if (!waited) return true;
    return ipc_failure(write, waited == ETIMEDOUT ? "deadline" : "poll_error",
                       waited == ETIMEDOUT ? write.error : waited);
}

bool ipc_complete(const IpcWrite &write) {
    if (write.reported)
        g_printerr("stage=kodi_ipc_recovered packet=%s waited_ms=%lld\n",
                   write.tag, ipc_elapsed_ms(write.started));
    return true;
}

bool send_packet_until(Output *out, const char *tag, const void *data, size_t length,
                       const IpcDeadline &deadline) {
    IpcWrite write(out, tag, length, deadline);
    while (transport_fd >= 0) {
        if (out && out->cancelled) return false;
        if (std::chrono::steady_clock::now() >= deadline)
            return ipc_failure(write, "deadline", write.error);
        const ssize_t written = send(transport_fd, data, length, MSG_NOSIGNAL | MSG_DONTWAIT);
        if (written == static_cast<ssize_t>(length)) return ipc_complete(write);
        if (written >= 0) return ipc_failure(write, "short_write", EIO);
        write.error = errno;
        if (!ipc_retry(write)) return false;
    }
    return false;
}

bool send_packet(const void *data, size_t length, const char *tag, Output *out = nullptr) {
    const auto deadline = std::chrono::steady_clock::now() +
        std::chrono::milliseconds(KODI_IPC_WRITE_TIMEOUT_MS);
    return send_packet_until(out, tag, data, length, deadline);
}

bool send_event(Output *out, const char *event) {
    char message[256];
    int length;
    if (strcmp(event, "start") == 0) {
        length = snprintf(message, sizeof(message),
            "J{\"event\":\"start\",\"protocol\":1,\"session\":\"%016llx\","
            "\"video_codec\":\"h264\",\"audio_codec\":\"%s\",\"audio_input_ct\":%u,\"await_subscriber\":%s%s}",
            static_cast<unsigned long long>(out->session),
            out->audio_ct.load() ? "aac" : "none", static_cast<unsigned>(out->audio_ct.load()),
            out->hls ? "true" : "false", out->flv ? ",\"container\":\"flv\"" : "");
    } else {
        length = snprintf(message, sizeof(message),
            "J{\"event\":\"%s\",\"protocol\":1,\"session\":\"%016llx\"}",
            event, static_cast<unsigned long long>(out->session));
    }
    return length > 0 && static_cast<size_t>(length) < sizeof(message)
        && send_packet(message, static_cast<size_t>(length), event,
                       strcmp(event, "end") == 0 ? nullptr : out);
}

void end_output(Output *out, bool force = false) {
    if (!out) return;
    std::lock_guard<std::mutex> guard(transport_lock);
    if (out->started && !out->end_sent && (!out->ended || force)) {
        send_event(out, "end");
        out->end_sent = true;
    }
    out->ended = true;
}

void cancel_retired_uri() {
    if (!retired_uri) return;
    Output out;
    out.session = retired_uri_session;
    out.started = true;
    out.ended = true;
    end_output(&out, true);
    retired_uri = false;
}

bool valid_ts(const unsigned char *data, size_t size) {
    if (!size || size % 188) return false;
    for (size_t offset = 0; offset < size; offset += 188) {
        if (data[offset] != 0x47 || (data[offset + 1] & 0x80)) return false;
    }
    return true;
}



struct TsPacket {
    unsigned pid;
    size_t payload;
    bool start, random_access;
};

bool ts_packet(const unsigned char *packet, TsPacket *result) {
    result->pid = ((packet[1] & 0x1f) << 8) | packet[2];
    result->start = (packet[1] & 0x40) != 0;
    result->random_access = false;
    result->payload = 4;
    const unsigned control = (packet[3] >> 4) & 3;
    if (control & 2) {
        const unsigned length = packet[4];
        if (length > 182) return false;
        result->random_access = length && (packet[5] & 0x40);
        result->payload += 1 + length;
    }
    return (control & 1) && result->payload < 188;
}

void uri_pat(Output *out, const unsigned char *section, size_t length) {
    for (size_t i = 8; i + 4 <= length - 4; i += 4) {
        if (section[i] || section[i+1]) {
            out->pmt_pid = ((section[i+2] & 0x1f) << 8) | section[i+3];
            return;
        }
    }
}

void uri_pmt(Output *out, const unsigned char *section, size_t length) {
    size_t i = 12 + (((section[10] & 0x0f) << 8) | section[11]);
    while (i + 5 <= length - 4) {
        if (section[i] == 0x1b)
            out->video_pid = ((section[i+1] & 0x1f) << 8) | section[i+2];
        i += 5 + (((section[i+3] & 0x0f) << 8) | section[i+4]);
    }
}

void uri_tables(Output *out, const unsigned char *packet, const TsPacket &shape) {
    if (!shape.start) return;
    if (shape.pid && shape.pid != static_cast<unsigned>(out->pmt_pid)) return;
    const size_t payload = shape.payload + 1 + packet[shape.payload];
    if (payload + 12 > 188) return;
    const unsigned char *section = packet + payload;
    const size_t length = 3 + (((section[1] & 0x0f) << 8) | section[2]);
    if (length < 12 || payload + length > 188) return;
    if (!shape.pid && section[0] == 0) uri_pat(out, section, length);
    else if (section[0] == 2) uri_pmt(out, section, length);
}

// This inspects our own two-track mux output, whose PAT/PMT fit one packet.
bool uri_joinable(Output *out, const unsigned char *data, size_t size) {
    bool rap = false;
    for (size_t offset = 0; offset < size; offset += 188) {
        const unsigned char *packet = data + offset;
        TsPacket shape;
        if (!ts_packet(packet, &shape)) continue;
        uri_tables(out, packet, shape);
        if (shape.pid == static_cast<unsigned>(out->video_pid) &&
                shape.start && shape.random_access) rap = true;
    }
    return rap && out->keyframe;
}

bool send_ts(Output *out, const unsigned char *data, size_t size) {
    // Preserve every packet through a scheduling pause, with one deadline
    // for the entire sample rather than a fresh timer for each fragment.
    const auto deadline = std::chrono::steady_clock::now() +
        std::chrono::milliseconds(KODI_IPC_WRITE_TIMEOUT_MS);
    std::vector<unsigned char> packet(9 + std::min(size, KODI_MAX_TS_PAYLOAD));
    packet[0] = out->flv ? 'F' : 'T';
    for (size_t i = 0; i < 8; ++i)
        packet[1 + i] = static_cast<unsigned char>(out->session >> (56 - 8 * i));
    for (size_t offset = 0; offset < size; offset += KODI_MAX_TS_PAYLOAD) {
        const size_t count = std::min(size - offset, KODI_MAX_TS_PAYLOAD);
        memcpy(packet.data() + 9, data + offset, count);
        const bool sent = send_packet_until(out, out->flv ? "flv" : "ts", packet.data(), count + 9, deadline);
        if (!sent) return false;
    }
    return true;
}

bool bootstrap_ts(Output *out, const unsigned char **data, size_t *size,
                  std::vector<unsigned char> *prefix) {
    if (out->bootstrap.size() + *size > KODI_MAX_INPUT_BYTES) return false;
    out->bootstrap.insert(out->bootstrap.end(), *data, *data + *size);
    if (!uri_joinable(out, *data, *size)) {
        *size = 0;
        return true;
    }
    prefix->swap(out->bootstrap);
    *data = prefix->data();
    *size = prefix->size();
    return true;
}

bool begin_output(Output *out) {
    if (out->started) return true;
    if (!send_event(out, "start")) return false;
    out->started = true;
    if (out->hls) wake_output(out);
    return true;
}

bool output_ts(Output *out, const unsigned char *data, size_t size, bool preroll = false) {
    if (!valid_ts(data, size)) return false;
    std::lock_guard<std::mutex> guard(transport_lock);
    if (out->cancelled || out->ended || out->failed) return true;
    if (!out->hls && (out->paused && !preroll)) return true;
    const bool initial = !out->started;
    std::vector<unsigned char> prefix;
    if (out->hls && initial && !bootstrap_ts(out, &data, &size, &prefix)) return false;
    if (!size || !out->keyframe) return true;
    if (!begin_output(out)) return false;
    if (!send_ts(out, data, size)) return false;
    if (!out->bootstrap_ready.exchange(true) && out->hls) wake_output(out);
    // Admit first TS before applying controls to that session.
    return !initial || !out->hls || !out->paused || send_event(out, "pause");
}


unsigned flv_u24(const unsigned char *data) {
    return (static_cast<unsigned>(data[0]) << 16) |
           (static_cast<unsigned>(data[1]) << 8) | data[2];
}

guint32 flv_u32(const unsigned char *data) {
    return (static_cast<guint32>(data[0]) << 24) |
           (static_cast<guint32>(data[1]) << 16) |
           (static_cast<guint32>(data[2]) << 8) | data[3];
}

void flv_put_time(unsigned char *data, guint32 timestamp) {
    data[4] = static_cast<unsigned char>(timestamp >> 16);
    data[5] = static_cast<unsigned char>(timestamp >> 8);
    data[6] = static_cast<unsigned char>(timestamp);
    data[7] = static_cast<unsigned char>(timestamp >> 24);
}

void flv_initial_origin(Output *out, const FlvStamp &stamp) {
    if (out->flv_origin_set) return;
    // URI tracks share running-time zero. A positive first video DTS must not
    // move the origin past leading audio that arrives later. Include observed
    // negative decoder preroll, but never revise a published clock afterward.
    out->flv_origin_ms = out->hls ? std::min<gint64>(0, stamp.dts_ms) : stamp.dts_ms;
    for (const auto *queue : {&out->flv_video, &out->flv_audio})
        if (!queue->empty())
            out->flv_origin_ms = std::min(out->flv_origin_ms, queue->front().dts_ms);
    out->flv_origin_set = true;
}

bool flv_normalized_stamp(Output *out, const FlvStamp &stamp, bool video,
                          guint32 *dts, gint32 *cts) {
    const gint64 normalized = stamp.dts_ms - out->flv_origin_ms;
    const gint64 composition = stamp.pts_ms - stamp.dts_ms;
    if (normalized < 0) {
        // An unseen later track can have earlier negative preroll. It cannot
        // be represented after this origin was published; fail, never clamp.
        g_printerr("stage=kodi_media_failure reason=flv_timestamp_before_origin source_role=%s dts_ms=%lld origin_ms=%lld\n",
                   video ? "video" : "audio", static_cast<long long>(stamp.dts_ms),
                   static_cast<long long>(out->flv_origin_ms));
        return false;
    }
    if (normalized > G_MAXUINT32 ||
            (video && (composition < -8388608 || composition > 8388607))) {
        g_printerr("stage=kodi_media_failure reason=flv_timestamp_range source_role=%s\n",
                   video ? "video" : "audio");
        return false;
    }
    *dts = static_cast<guint32>(normalized);
    *cts = video ? static_cast<gint32>(composition) : 0;
    return true;
}

bool flv_media_stamp(Output *out, std::vector<unsigned char> *tag, bool video) {
    std::lock_guard<std::mutex> guard(out->flv_lock);
    auto &pending = video ? out->flv_video : out->flv_audio;
    const size_t framing = video ? 20 : 17;
    if (pending.empty() || pending.front().bytes != tag->size() - framing)
        return false;
    const FlvStamp stamp = pending.front();
    flv_initial_origin(out, stamp);
    guint32 dts;
    gint32 cts;
    if (!flv_normalized_stamp(out, stamp, video, &dts, &cts)) return false;
    flv_put_time(tag->data(), dts);
    if (video) {
        // FLV CompositionTime is signed24. Stock flvmux clamps negative
        // offsets; retain the exact input association and restore that field.
        const guint32 encoded = static_cast<guint32>(cts);
        (*tag)[13] = static_cast<unsigned char>(encoded >> 16);
        (*tag)[14] = static_cast<unsigned char>(encoded >> 8);
        (*tag)[15] = static_cast<unsigned char>(encoded);
    }
    out->flv_last_dts = dts;
    pending.pop_front();
    return true;
}

bool flv_file_header(Output *out, const unsigned char *data, size_t size) {
    if (size != 13 || memcmp(data, "FLV", 3) || data[3] != 1 ||
            (data[4] & ~5) || flv_u32(data + 5) != 9 || flv_u32(data + 9))
        return false;
    out->flv_header = true;
    return true;
}

bool flv_tag_envelope(const unsigned char *data, size_t size) {
    if (size < 15 || size > KODI_MAX_INPUT_BYTES + 20) return false;
    return flv_u24(data + 1) == size - 15 && !flv_u24(data + 8) &&
        flv_u32(data + size - 4) == size - 4;
}

bool flv_tag_codec(const unsigned char *data, size_t size) {
    switch (data[0]) {
    case 9:
        return size >= 20 && (data[11] & 15) == 7 && data[12] <= 2;
    case 8:
        return size >= 17 && (data[11] >> 4) == 10 && data[12] <= 1;
    case 18:
        return true;
    default:
        return false;
    }
}

bool flv_is_media(const unsigned char *data) {
    return (data[0] == 9 || data[0] == 8) && data[12] == 1;
}

bool flv_tag(Output *out, const unsigned char *data, size_t size,
             std::vector<unsigned char> *corrected, bool *keyframe) {
    *keyframe = false;
    if (!out->flv_header) return flv_file_header(out, data, size);
    if (!flv_tag_envelope(data, size) || !flv_tag_codec(data, size)) return false;
    corrected->assign(data, data + size);
    if (flv_is_media(data)) {
        const bool video = data[0] == 9;
        if (!flv_media_stamp(out, corrected, video)) return false;
        *keyframe = video && (data[11] >> 4) == 1 && out->keyframe;
    } else {
        // onMetaData describes the whole file. A nonzero script-tag timestamp
        // makes FFmpeg expose that global metadata as a timed text stream.
        flv_put_time(corrected->data(), data[0] == 18 ? 0 : out->flv_last_dts);
    }
    return true;
}

bool flv_bootstrap(Output *out, bool keyframe) {
    if (!keyframe || out->bootstrap_ready.exchange(true)) return true;
    if (!out->hls) return true;
    wake_output(out);
    // The receiver admits only a complete config plus real IDR, not headers.
    return !out->paused || send_event(out, "pause");
}

bool flv_discard_paused(Output *out, bool preroll,
                        const std::vector<unsigned char> &corrected) {
    return !out->hls && out->paused && !preroll && !corrected.empty() &&
        flv_is_media(corrected.data());
}

bool output_flv(Output *out, const unsigned char *data, size_t size, bool preroll) {
    std::lock_guard<std::mutex> guard(transport_lock);
    if (out->cancelled || out->ended || out->failed) return true;
    std::vector<unsigned char> corrected;
    bool keyframe = false;
    if (!flv_tag(out, data, size, &corrected, &keyframe)) {
        g_printerr("stage=kodi_media_failure reason=flv_tag_timestamp_contract\n");
        return false;
    }
    // Consume timestamp associations for already queued media even while the
    // phone is paused. Keep the real initialization tags for its next IDR.
    if (flv_discard_paused(out, preroll, corrected)) return true;
    if (!begin_output(out)) return false;
    if (!corrected.empty()) data = corrected.data();
    if (!send_ts(out, data, size)) return false;
    return flv_bootstrap(out, keyframe);
}

bool output_media(Output *out, const unsigned char *data, size_t size, bool preroll = false) {
    return out->flv ? output_flv(out, data, size, preroll) :
                      output_ts(out, data, size, preroll);
}

GstFlowReturn new_sample(GstAppSink *sink, gpointer opaque) {
    Output *out = static_cast<Output *>(opaque);
    GstSample *sample = gst_app_sink_pull_sample(sink);
    if (!sample) return GST_FLOW_EOS;
    if (out->skip_preroll.exchange(false)) {
        gst_sample_unref(sample);
        return GST_FLOW_OK;
    }
    GstBuffer *buffer = gst_sample_get_buffer(sample);
    GstMapInfo map {};
    bool okay = buffer && gst_buffer_map(buffer, &map, GST_MAP_READ);
    if (okay) {
        okay = output_media(out, map.data, map.size);
        gst_buffer_unmap(buffer, &map);
    }
    gst_sample_unref(sample);
    if (!okay && out->cancelled) return GST_FLOW_FLUSHING;
    if (!okay) out->failed = true;
    return okay ? GST_FLOW_OK : GST_FLOW_ERROR;
}

size_t nal_start(const unsigned char *data, size_t size, size_t begin) {
    for (size_t i = begin; i + 3 < size; ++i) {
        if (data[i] || data[i + 1]) continue;
        if (data[i + 2] == 1) return i + 3;
        if (data[i + 2] == 0 && data[i + 3] == 1) return i + 4;
    }
    return size;
}

bool has_idr(const unsigned char *data, size_t size) {
    size_t begin = nal_start(data, size, 0);
    while (begin < size) {
        if ((data[begin] & 0x9f) == 5) return true;
        begin = nal_start(data, size, begin + 1);
    }
    return false;
}

bool has_avc_idr(const unsigned char *data, size_t size, unsigned length_size) {
    if (!length_size || length_size > 4 || length_size == 3) return false;
    bool idr = false;
    size_t offset = 0;
    while (offset < size) {
        if (size - offset < length_size) return false;
        size_t length = 0;
        for (unsigned i = 0; i < length_size; ++i)
            length = (length << 8) | data[offset++];
        if (!length || length > size - offset) return false;
        idr = idr || (data[offset] & 0x9f) == 5;
        offset += length;
    }
    return idr;
}

unsigned avc_length_size(const GstStructure *shape) {
    const GValue *value = gst_structure_get_value(shape, "codec_data");
    GstBuffer *config = value && GST_VALUE_HOLDS_BUFFER(value) ?
        gst_value_get_buffer(value) : nullptr;
    unsigned char header[5] {};
    if (!config || gst_buffer_get_size(config) < sizeof(header) ||
            gst_buffer_extract(config, 0, header, sizeof(header)) != sizeof(header) ||
            header[0] != 1) return 0;
    return (header[4] & 3) + 1;
}

struct VideoShape {
    int width = 0, height = 0;
    unsigned length_size = 0;
};

VideoShape parsed_video_shape(GstPad *pad, bool flv) {
    VideoShape result;
    GstCaps *caps = gst_pad_get_current_caps(pad);
    if (caps && !gst_caps_is_empty(caps)) {
        const GstStructure *shape = gst_caps_get_structure(caps, 0);
        gst_structure_get_int(shape, "width", &result.width);
        gst_structure_get_int(shape, "height", &result.height);
        if (flv) result.length_size = avc_length_size(shape);
    }
    if (caps) gst_caps_unref(caps);
    return result;
}

GstPadProbeReturn parsed_video(GstPad *pad, GstPadProbeInfo *info, gpointer opaque) {
    Output *out = static_cast<Output *>(opaque);
    GstBuffer *buffer = GST_PAD_PROBE_INFO_BUFFER(info);
    if (!buffer || GST_BUFFER_FLAG_IS_SET(buffer, GST_BUFFER_FLAG_DELTA_UNIT))
        return GST_PAD_PROBE_OK;
    const VideoShape shape = parsed_video_shape(pad, out->flv);
    GstMapInfo map {};
    bool idr = false;
    if (shape.width > 0 && shape.height > 0 && gst_buffer_map(buffer, &map, GST_MAP_READ)) {
        idr = out->flv ? has_avc_idr(map.data, map.size, shape.length_size) :
                         has_idr(map.data, map.size);
        if (idr && !out->keyframe.exchange(true))
            g_printerr("stage=kodi_video_ready width=%d height=%d bytes=%zu\n",
                       shape.width, shape.height, map.size);
        gst_buffer_unmap(buffer, &map);
    }
    if (!idr) {
        // h264parse also marks non-IDR I-slices as non-delta. They cannot
        // initialize a fresh decoder, so do not advertise them as TS RAPs.
        buffer = gst_buffer_make_writable(buffer);
        GST_PAD_PROBE_INFO_DATA(info) = buffer;
        if (!buffer) return GST_PAD_PROBE_DROP;
        GST_BUFFER_FLAG_SET(buffer, GST_BUFFER_FLAG_DELTA_UNIT);
    }
    return GST_PAD_PROBE_OK;
}

void wake_output(Output *out) {
    if (out->wake_fd < 0) return;
    uint64_t one = 1;
    (void) write(out->wake_fd, &one, sizeof(one));
}

void fail_output(Output *out, const char *stage) {
    out->failed = true;
    end_output(out);
    wake_output(out);
    g_printerr("stage=kodi_media_failure reason=%s\n", stage);
}


struct FlvInput {
    Output *out;
    bool audio, attached = false;
    GstSegment segment;
    FlvInput(Output *owner, bool is_audio) : out(owner), audio(is_audio) {
        gst_segment_init(&segment, GST_FORMAT_TIME);
    }
};

bool flv_time_ms(const GstSegment &segment, GstClockTime timestamp, gint64 *result) {
    if (!GST_CLOCK_TIME_IS_VALID(timestamp) || segment.format != GST_FORMAT_TIME)
        return false;
    guint64 magnitude = 0;
    const int sign = gst_segment_to_running_time_full(
        &segment, GST_FORMAT_TIME, timestamp, &magnitude);
    if (!sign) return false;
    // Quantize each original timestamp to FLV's millisecond clock. Floor
    // negative times too; no frame-rate interpolation or monotonic clamp.
    const gint64 whole = static_cast<gint64>(magnitude / GST_MSECOND);
    *result = sign < 0 ? -whole - (magnitude % GST_MSECOND ? 1 : 0) : whole;
    return true;
}

bool flv_audio_caps(GstPad *pad) {
    GstCaps *caps = gst_pad_get_current_caps(pad);
    bool valid = false;
    if (caps && !gst_caps_is_empty(caps)) {
        const GstStructure *shape = gst_caps_get_structure(caps, 0);
        const GValue *value = gst_structure_get_value(shape, "codec_data");
        GstBuffer *config = value && GST_VALUE_HOLDS_BUFFER(value) ?
            gst_value_get_buffer(value) : nullptr;
        unsigned char bytes[2] {};
        valid = config && gst_buffer_get_size(config) >= sizeof(bytes) &&
            gst_buffer_extract(config, 0, bytes, sizeof(bytes)) == sizeof(bytes) &&
            (bytes[0] >> 3) == 2;
    }
    if (caps) gst_caps_unref(caps);
    return valid;
}

bool flv_attach_audio(FlvInput *input, GstPad *source) {
    if (!input->audio || input->attached) return true;
    if (!flv_audio_caps(source)) return false;
    GstPad *sink = gst_element_request_pad_simple(input->out->mux, "audio");
    if (!sink) return false;
    const bool linked = gst_pad_link(source, sink) == GST_PAD_LINK_OK;
    if (!linked) gst_element_release_request_pad(input->out->mux, sink);
    gst_object_unref(sink);
    input->attached = linked;
    // gst_pad_push_data rechecks sticky events after this BUFFER probe,
    // forwarding the real stream-start/caps/segment to the newly linked pad.
    return linked;
}

void flv_input_event(FlvInput *input, GstEvent *event) {
    if (GST_EVENT_TYPE(event) == GST_EVENT_SEGMENT) {
        const GstSegment *segment = nullptr;
        gst_event_parse_segment(event, &segment);
        if (segment) input->segment = *segment;
    } else if (GST_EVENT_TYPE(event) == GST_EVENT_FLUSH_START) {
        std::lock_guard<std::mutex> guard(input->out->flv_lock);
        (input->audio ? input->out->flv_audio : input->out->flv_video).clear();
    }
}

bool flv_input_stamp(FlvInput *input, GstBuffer *buffer, FlvStamp *stamp) {
    stamp->bytes = gst_buffer_get_size(buffer);
    GstClockTime dts = GST_BUFFER_DTS(buffer);
    // AAC has no picture reordering; its presentation timestamp is also
    // its decoding time when the upstream audio parser omits DTS.
    if (input->audio && !GST_CLOCK_TIME_IS_VALID(dts)) dts = GST_BUFFER_PTS(buffer);
    return stamp->bytes && stamp->bytes <= KODI_MAX_INPUT_BYTES &&
        flv_time_ms(input->segment, GST_BUFFER_PTS(buffer), &stamp->pts_ms) &&
        flv_time_ms(input->segment, dts, &stamp->dts_ms);
}

bool flv_queue_stamp(FlvInput *input, const FlvStamp &stamp) {
    std::lock_guard<std::mutex> guard(input->out->flv_lock);
    auto &pending = input->audio ? input->out->flv_audio : input->out->flv_video;
    if (pending.size() >= 256) return false;
    pending.push_back(stamp);
    return true;
}

GstPadProbeReturn flv_input(GstPad *pad, GstPadProbeInfo *info, gpointer opaque) {
    auto *input = static_cast<FlvInput *>(opaque);
    Output *out = input->out;
    if (GST_PAD_PROBE_INFO_TYPE(info) & GST_PAD_PROBE_TYPE_EVENT_DOWNSTREAM) {
        flv_input_event(input, GST_PAD_PROBE_INFO_EVENT(info));
        return GST_PAD_PROBE_OK;
    }
    GstBuffer *buffer = GST_PAD_PROBE_INFO_BUFFER(info);
    if (!buffer || out->cancelled || out->failed) return GST_PAD_PROBE_DROP;
    if (!gst_buffer_get_size(buffer) && GST_BUFFER_FLAG_IS_SET(buffer, GST_BUFFER_FLAG_GAP))
        return GST_PAD_PROBE_DROP;
    FlvStamp stamp {};
    if (!flv_input_stamp(input, buffer, &stamp)) {
        fail_output(out, "flv_input_timestamp");
        return GST_PAD_PROBE_DROP;
    }
    const bool queued = flv_queue_stamp(input, stamp);
    if (!queued || !flv_attach_audio(input, pad)) {
        fail_output(out, queued ? "flv_audio_attach" : "flv_timestamp_queue");
        return GST_PAD_PROBE_DROP;
    }
    return GST_PAD_PROBE_OK;
}

bool install_flv_input(Output *out, GstPad *pad, bool audio) {
    if (!pad) return false;
    auto *input = new FlvInput(out, audio);
    const gulong id = gst_pad_add_probe(pad,
        static_cast<GstPadProbeType>(GST_PAD_PROBE_TYPE_BUFFER |
            GST_PAD_PROBE_TYPE_EVENT_DOWNSTREAM | GST_PAD_PROBE_TYPE_EVENT_FLUSH),
        flv_input, input, [](gpointer value) { delete static_cast<FlvInput *>(value); });
    if (!id) delete input;
    return id != 0;
}

const char *source_role(GstObject *source) {
    const char *name = source ? GST_OBJECT_NAME(source) : nullptr;
    if (name && strcmp(name, "video_src") == 0) return "video";
    if (name && strcmp(name, "audio_src") == 0) return "audio";
    return "other";
}

const char *safe_flow_name(int value) {
    switch (value) {
        case GST_FLOW_OK:
        case GST_FLOW_NOT_LINKED:
        case GST_FLOW_FLUSHING:
        case GST_FLOW_EOS:
        case GST_FLOW_NOT_NEGOTIATED:
        case GST_FLOW_ERROR:
        case GST_FLOW_NOT_SUPPORTED:
            return gst_flow_get_name(static_cast<GstFlowReturn>(value));
        default: return "unknown";
    }
}

void log_pipeline_error(GstMessage *message) {
    GError *error = nullptr;
    gst_message_parse_error(message, &error, nullptr);
    const char *factory_name = "unknown";
    if (GST_IS_ELEMENT(GST_MESSAGE_SRC(message))) {
        GstElementFactory *factory = gst_element_get_factory(GST_ELEMENT(GST_MESSAGE_SRC(message)));
        if (factory) factory_name = gst_plugin_feature_get_name(GST_PLUGIN_FEATURE(factory));
    }
    const GstStructure *details = nullptr;
    gst_message_parse_error_details(message, &details);
    int flow = 0;
    const bool has_flow = details && gst_structure_get_int(details, "flow-return", &flow);
    // Typed flow details and our static source roles are safe to expose.
    // Error text/debug and arbitrary element names can contain signed URLs.
    g_printerr("stage=kodi_media_error domain=%s code=%d factory=%s source_role=%s flow=%s flow_code=%d\n",
        error ? g_quark_to_string(error->domain) : "unknown",
        error ? error->code : 0, factory_name, source_role(GST_MESSAGE_SRC(message)),
        has_flow ? safe_flow_name(flow) : "unknown", flow);
    if (error) g_error_free(error);
}

void uri_eof(Output *out) {
    out->eos = true;
    {
        std::lock_guard<std::mutex> guard(transport_lock);
        if (out->started && !out->ended) send_event(out, "eof");
        out->ended = true;
    }
    wake_output(out);
}

GstBusSyncReply bus_message(GstBus *, GstMessage *message, gpointer opaque) {
    Output *out = static_cast<Output *>(opaque);
    if (GST_MESSAGE_TYPE(message) == GST_MESSAGE_ERROR) {
        log_pipeline_error(message);
        fail_output(out, "pipeline_error");
    }
    if (GST_MESSAGE_TYPE(message) == GST_MESSAGE_EOS) {
        if (!out->hls) return GST_BUS_PASS;
        uri_eof(out);
    }
    gst_message_unref(message);
    return GST_BUS_DROP;
}

void request_output_stop(Output *out, bool cancel) {
    // Explicit cancellation interrupts a blocked writer before NULL waits for
    // streaming threads. A normal mirror EOF still drains its pending sample.
    if (!cancel && !out->hls) return;
    out->cancelled = true;
    wake_output(out);
}

void stop_media(bool cancel = false) {
    if (!media.pipeline) return;
    request_output_stop(media.output.get(), cancel);
    if (media.output->hls) {
        {
            std::lock_guard<std::mutex> guard(media.output->control_lock);
            gst_element_set_state(media.pipeline, GST_STATE_NULL);
        }
        if (media.uri_worker.joinable()) media.uri_worker.join();
    }
    if (media.video) gst_app_src_end_of_stream(GST_APP_SRC(media.video));
    if (media.audio) gst_app_src_end_of_stream(GST_APP_SRC(media.audio));
    GstMessage *message = media.output->hls ? nullptr :
        gst_bus_timed_pop_filtered(media.bus, 500 * GST_MSECOND, GST_MESSAGE_EOS);
    if (message) gst_message_unref(message);
    gst_element_set_state(media.pipeline, GST_STATE_NULL);
    if (media.output->hls && media.output->started && media.output->eos &&
            !cancel && !media.output->end_sent) {
        retired_uri_session = media.output->session;
        retired_uri = true;
    }
    end_output(media.output.get(), cancel);
    gst_bus_set_sync_handler(media.bus, nullptr, nullptr, nullptr);
    if (media.video) gst_object_unref(media.video);
    if (media.audio) gst_object_unref(media.audio);
    if (media.sink) gst_object_unref(media.sink);
    if (media.uri_source) gst_object_unref(media.uri_source);
    gst_object_unref(media.bus);
    gst_object_unref(media.pipeline);
    media = Media();
    waiting_keyframe = true;
}

bool recover_failed_pipeline() {
    if (!media.output || !media.output->failed) return true;
    stop_media();
    return allow_pipeline_recovery();
}

void set_caps(GstElement *source, const char *description) {
    GstCaps *caps = gst_caps_from_string(description);
    gst_app_src_set_caps(GST_APP_SRC(source), caps);
    gst_caps_unref(caps);
}

void set_audio_caps(bool adts) {
    if (!media.audio) return;
    if (audio_ct == 8) {
        set_caps(media.audio, "audio/mpeg,mpegversion=(int)4,channels=(int)2,"
            "rate=(int)44100,stream-format=raw,codec_data=(buffer)f8e85000");
    } else if (adts) {
        set_caps(media.audio, "audio/mpeg,mpegversion=(int)4,channels=(int)2,"
            "rate=(int)44100,stream-format=adts");
    } else {
        set_caps(media.audio, "audio/mpeg,mpegversion=(int)4,channels=(int)2,"
            "rate=(int)44100,stream-format=raw,codec_data=(buffer)1210");
    }
}

bool init_gstreamer() {
    GError *error = nullptr;
    const bool okay = gst_init_check(nullptr, nullptr, &error);
    if (error) g_error_free(error);
    return okay;
}

std::string mirror_pipeline_description(bool flv) {
    std::string launch =
        "appsrc name=video_src format=time is-live=true block=false max-bytes=2097152 "
        "! h264parse name=parser config-interval=-1 ";
    launch += flv ? "! video/x-h264,stream-format=avc,alignment=au ! mux. " :
                        "! video/x-h264,stream-format=byte-stream,alignment=au ! mux. ";
    // The encoder branch is bounded and only receives actual phone audio.
    // In FLV mode its mux pad is created on the first encoded AAC buffer.
    launch +=
        "appsrc name=audio_src format=time is-live=true block=false max-bytes=1048576 "
        "! aacparse ! avdec_aac ! audioconvert ! audioresample "
        "! audio/x-raw,format=F32LE,rate=44100,channels=2,layout=interleaved "
        "! avenc_aac bitrate=128000 ! aacparse ";
    launch += flv ?
        "! capsfilter name=encoded_audio caps=\"audio/mpeg,mpegversion=4,profile=lc,stream-format=raw\" " :
        "! audio/mpeg,mpegversion=4,stream-format=adts ! mux. ";
    launch += flv ?
        "flvmux name=mux streamable=true enforce-increasing-timestamps=false skip-backwards-streams=false " :
        "mpegtsmux name=mux alignment=0 pat-interval=9000 pmt-interval=9000 ";
    launch += "! appsink name=output emit-signals=true sync=false max-buffers=8";
    return launch;
}

bool mirror_input_probes(GstElement *pipeline, Output *out) {
    GstElement *parser = gst_bin_get_by_name(GST_BIN(pipeline), "parser");
    GstPad *pad = gst_element_get_static_pad(parser, "src");
    gst_pad_add_probe(pad, GST_PAD_PROBE_TYPE_BUFFER, parsed_video,
                     out, nullptr);
    bool inputs_ready = !out->flv || install_flv_input(out, pad, false);
    gst_object_unref(pad);
    gst_object_unref(parser);
    if (out->flv) {
        GstElement *encoded = gst_bin_get_by_name(GST_BIN(pipeline), "encoded_audio");
        GstPad *source = encoded ? gst_element_get_static_pad(encoded, "src") : nullptr;
        inputs_ready = inputs_ready && install_flv_input(out, source, true);
        if (source) gst_object_unref(source);
        if (encoded) gst_object_unref(encoded);
    }
    return inputs_ready;
}

bool create_pipeline(uint64_t timestamp) {
    if (!init_gstreamer()) return false;
    GError *error = nullptr;
    std::unique_ptr<Output> out(new Output());
    if (getrandom(&out->session, sizeof(out->session), 0) != sizeof(out->session))
        return false;
    out->audio_ct = audio_ct;
    out->flv = use_framed_flv;
    const std::string launch = mirror_pipeline_description(out->flv);
    GstElement *pipeline = gst_parse_launch(launch.c_str(), &error);
    if (error || !pipeline) {
        if (error) {
            g_printerr("stage=kodi_mux_create_error domain=%s code=%d\n",
                       g_quark_to_string(error->domain), error->code);
            g_error_free(error);
        }
        if (pipeline) gst_object_unref(pipeline);
        return false;
    }
    media.pipeline = pipeline;
    media.output = std::move(out);
    media.origin = timestamp;
    media.video = gst_bin_get_by_name(GST_BIN(pipeline), "video_src");
    media.audio = gst_bin_get_by_name(GST_BIN(pipeline), "audio_src");
    media.sink = gst_bin_get_by_name(GST_BIN(pipeline), "output");
    media.bus = gst_element_get_bus(pipeline);
    media.output->pipeline = pipeline;
    media.output->mux = gst_bin_get_by_name(GST_BIN(pipeline), "mux");
    gst_object_unref(media.output->mux); // pipeline owns the borrowed mux
    // GstBaseTsMux (1.26) only skips empty pads on an aggregate timeout.
    // Keep its normal live-clock path: GstAggregator's inactive-pad fast path
    // passes timeout=false while the mux still waits for the unused audio pad.
    set_caps(media.video, "video/x-h264,stream-format=byte-stream,alignment=au");
    set_audio_caps(true);
    if (!mirror_input_probes(pipeline, media.output.get())) {
        stop_media();
        return false;
    }
    g_signal_connect(media.sink, "new-sample", G_CALLBACK(new_sample), media.output.get());
    gst_bus_set_sync_handler(media.bus, bus_message, media.output.get(), nullptr);
    if (gst_element_set_state(pipeline, GST_STATE_PLAYING) == GST_STATE_CHANGE_FAILURE) {
        stop_media();
        return false;
    }
    return true;
}


GstFlowReturn new_preroll(GstAppSink *sink, gpointer opaque) {
    Output *out = static_cast<Output *>(opaque);
    GstSample *sample = gst_app_sink_pull_preroll(sink);
    if (!sample) return GST_FLOW_EOS;
    if (out->priming || out->cancelled) {
        gst_sample_unref(sample);
        return GST_FLOW_OK;
    }
    GstBuffer *buffer = gst_sample_get_buffer(sample);
    GstMapInfo map {};
    bool okay = buffer && gst_buffer_map(buffer, &map, GST_MAP_READ);
    if (okay) {
        okay = output_media(out, map.data, map.size, true);
        gst_buffer_unmap(buffer, &map);
    }
    // Appsink repeats this preroll as its first PLAYING sample.
    if (okay) out->skip_preroll = true;
    gst_sample_unref(sample);
    if (!okay && out->cancelled) return GST_FLOW_FLUSHING;
    if (!okay) fail_output(out, "preroll_transport");
    return okay ? GST_FLOW_OK : GST_FLOW_ERROR;
}

bool flv_running_segment(const GstSegment *source, GstSegment *running) {
    if (!source || source->format != GST_FORMAT_TIME ||
            source->rate != 1.0 || source->applied_rate != 1.0 || source->offset)
        return false;
    *running = *source;
    running->start = gst_segment_to_running_time(source, GST_FORMAT_TIME, source->start);
    running->base = running->start;
    if (GST_CLOCK_TIME_IS_VALID(source->stop))
        running->stop = gst_segment_to_running_time(source, GST_FORMAT_TIME, source->stop);
    if (GST_CLOCK_TIME_IS_VALID(source->position))
        running->position = gst_segment_to_running_time(source, GST_FORMAT_TIME, source->position);
    // Buffers from streamable flvmux already contain running-time PTS. Keep
    // their identity clock mapping while time retains the source seek position.
    return GST_CLOCK_TIME_IS_VALID(running->start) &&
        (!GST_CLOCK_TIME_IS_VALID(source->stop) || GST_CLOCK_TIME_IS_VALID(running->stop)) &&
        (!GST_CLOCK_TIME_IS_VALID(source->position) || GST_CLOCK_TIME_IS_VALID(running->position));
}

GstPadProbeReturn flv_output_segment(GstPad *, GstPadProbeInfo *info, gpointer opaque) {
    GstEvent *event = GST_PAD_PROBE_INFO_EVENT(info);
    if (GST_EVENT_TYPE(event) != GST_EVENT_SEGMENT) return GST_PAD_PROBE_OK;
    const GstSegment *source = nullptr;
    gst_event_parse_segment(event, &source);
    GstSegment running;
    if (!flv_running_segment(source, &running)) {
        fail_output(static_cast<Output *>(opaque), "flv_output_segment");
        return GST_PAD_PROBE_DROP;
    }
    GstEvent *replacement = gst_event_new_segment(&running);
    gst_event_set_seqnum(replacement, gst_event_get_seqnum(event));
    gst_event_set_running_time_offset(replacement, gst_event_get_running_time_offset(event));
    GST_PAD_PROBE_INFO_DATA(info) = replacement;
    gst_event_unref(event);
    return GST_PAD_PROBE_OK;
}

bool install_flv_output(Output *out, GstElement *sink) {
    if (!out->flv) return true;
    GstPad *pad = gst_element_get_static_pad(sink, "sink");
    if (!pad) return false;
    const gulong id = gst_pad_add_probe(pad, GST_PAD_PROBE_TYPE_EVENT_DOWNSTREAM,
                                       flv_output_segment, out, nullptr);
    gst_object_unref(pad);
    return id != 0;
}

void uri_source_setup(GstElement *, GstElement *source, gpointer) {
    GObjectClass *klass = G_OBJECT_GET_CLASS(source);
    if (g_object_class_find_property(klass, "timeout"))
        g_object_set(source, "timeout", 5u, nullptr);
    if (g_object_class_find_property(klass, "retries"))
        g_object_set(source, "retries", 0, nullptr);
}

enum UriStream { URI_UNSUPPORTED, URI_VIDEO, URI_AUDIO, URI_DRAIN };

UriStream uri_stream(GstPad *pad) {
    GstCaps *caps = gst_pad_get_current_caps(pad);
    if (!caps) caps = gst_pad_query_caps(pad, nullptr);
    if (!caps) return URI_UNSUPPORTED;
    if (gst_caps_is_empty(caps) || gst_caps_is_any(caps)) {
        gst_caps_unref(caps);
        return URI_UNSUPPORTED;
    }
    const GstStructure *shape = gst_caps_get_structure(caps, 0);
    const char *type = gst_structure_get_name(shape);
    int mpegversion = 0;
    gst_structure_get_int(shape, "mpegversion", &mpegversion);
    UriStream result = URI_DRAIN;
    if (strcmp(type, "video/x-h264") == 0) result = URI_VIDEO;
    else if (strcmp(type, "audio/mpeg") == 0 && mpegversion == 4) result = URI_AUDIO;
    else if (g_str_has_prefix(type, "video/") || g_str_has_prefix(type, "audio/"))
        result = URI_UNSUPPORTED;
    gst_caps_unref(caps);
    return result;
}

const char *uri_branch_description(UriStream kind, bool flv) {
    switch (kind) {
    case URI_VIDEO:
        if (flv) return "queue max-size-bytes=2097152 max-size-time=2000000000 max-size-buffers=0 "
            "! h264parse name=uri_h264_parser config-interval=-1 "
            "! capsfilter caps=\"video/x-h264,stream-format=avc,alignment=au\"";
        return "queue max-size-bytes=2097152 max-size-time=2000000000 max-size-buffers=0 "
               "! h264parse name=uri_h264_parser config-interval=-1 "
               "! capsfilter caps=\"video/x-h264,stream-format=byte-stream,alignment=au\"";
    case URI_AUDIO:
        if (flv) return "queue max-size-bytes=1048576 max-size-time=2000000000 max-size-buffers=0 "
            "! aacparse ! capsfilter caps=\"audio/mpeg,mpegversion=4,profile=lc,stream-format=raw\"";
        return "queue max-size-bytes=1048576 max-size-time=2000000000 max-size-buffers=0 "
               "! aacparse ! capsfilter caps=\"audio/mpeg,mpegversion=4,profile=lc,stream-format=adts\"";
    default:
        return "queue max-size-bytes=65536 max-size-time=0 max-size-buffers=4 "
               "! fakesink sync=false async=false";
    }
}

bool uri_branch_output(Output *out, UriStream kind, GstElement *branch) {
    if (kind != URI_DRAIN && out->flv) {
        GstPad *source = gst_element_get_static_pad(branch, "src");
        const bool configured = install_flv_input(out, source, kind == URI_AUDIO);
        if (source) gst_object_unref(source);
        if (!configured) return false;
    }
    if (kind != URI_DRAIN && !(out->flv && kind == URI_AUDIO) &&
            !gst_element_link(branch, out->mux)) return false;
    return true;
}

GstElement *uri_branch(Output *out, UriStream kind) {
    GError *error = nullptr;
    GstElement *branch = gst_parse_bin_from_description(uri_branch_description(kind, out->flv), TRUE, &error);
    if (!branch || error) {
        if (error) g_error_free(error);
        if (branch) gst_object_unref(branch);
        return nullptr;
    }
    if (!gst_bin_add(GST_BIN(out->pipeline), branch)) {
        gst_object_unref(branch);
        return nullptr;
    }
    if (!uri_branch_output(out, kind, branch)) return nullptr;
    return branch;
}

void uri_video_probe(Output *out, GstElement *branch) {
    GstElement *parser = gst_bin_get_by_name(GST_BIN(branch), "uri_h264_parser");
    GstPad *parsed = gst_element_get_static_pad(parser, "src");
    gst_pad_add_probe(parsed, GST_PAD_PROBE_TYPE_BUFFER, parsed_video, out, nullptr);
    gst_object_unref(parsed);
    gst_object_unref(parser);
    out->video_linked = true;
}

void uri_pad_added(GstElement *, GstPad *pad, gpointer opaque) {
    Output *out = static_cast<Output *>(opaque);
    std::lock_guard<std::mutex> guard(out->branch_lock);
    if (out->cancelled || out->failed) return;
    UriStream kind = uri_stream(pad);
    if (kind == URI_UNSUPPORTED) {
        fail_output(out, "unsupported_codec");
        return;
    }
    if (kind == URI_VIDEO && out->video_linked) kind = URI_DRAIN;
    if (kind == URI_AUDIO && out->audio_linked) kind = URI_DRAIN;
    GstElement *branch = uri_branch(out, kind);
    if (!branch) {
        fail_output(out, "stream_branch");
        return;
    }
    if (kind == URI_VIDEO) uri_video_probe(out, branch);
    if (kind == URI_AUDIO) {
        out->audio_linked = true;
        out->audio_ct = 4;
    }
    GstPad *sink = gst_element_get_static_pad(branch, "sink");
    const bool linked = sink && gst_pad_link(pad, sink) == GST_PAD_LINK_OK;
    if (sink) gst_object_unref(sink);
    if (!linked || !gst_element_sync_state_with_parent(branch))
        fail_output(out, "stream_source_link");
}

bool uri_active(Output *out) {
    return !out->cancelled && !out->failed && !out->eos;
}

int remaining_ms(const std::chrono::steady_clock::time_point &deadline) {
    const auto count = std::chrono::duration_cast<std::chrono::milliseconds>(
        deadline - std::chrono::steady_clock::now()).count();
    return count > 0 ? static_cast<int>(count) : 0;
}

void drain_wake(Output *out) {
    uint64_t value;
    (void) read(out->wake_fd, &value, sizeof(value));
}

bool uri_wait_wake(Output *out, int timeout) {
    pollfd wake {out->wake_fd, POLLIN, 0};
    const int result = poll(&wake, 1, timeout);
    if (result < 0 && errno == EINTR) return true;
    if (result <= 0 || !(wake.revents & POLLIN)) return false;
    drain_wake(out);
    return true;
}

int uri_poll_feedback(Output *out, int fd, int timeout) {
    pollfd descriptors[2] = {{fd, POLLIN, 0}, {out->wake_fd, POLLIN, 0}};
    const int count = poll(descriptors, 2, timeout);
    if (count < 0 && errno == EINTR) return 0;
    if (count <= 0) return -1;
    if (descriptors[1].revents) drain_wake(out);
    if (!uri_active(out)) return -1;
    if (descriptors[0].revents & (POLLERR | POLLHUP | POLLNVAL)) return -1;
    return (descriptors[0].revents & POLLIN) ? 1 : 0;
}

int uri_feedback(int fd, const char *expected, size_t expected_length) {
    std::lock_guard<std::mutex> guard(transport_lock);
    if (fd != transport_fd) return -1;
    char packet[256];
    const ssize_t length = recv(fd, packet, sizeof(packet), MSG_DONTWAIT | MSG_TRUNC);
    if (length < 0 && (errno == EINTR || errno == EAGAIN)) return 0;
    if (length <= 0) return -1;
    return static_cast<size_t>(length) == expected_length &&
        memcmp(packet, expected, expected_length) == 0 ? 1 : 0;
}

bool uri_wait_subscriber(Output *out) {
    char expected[128];
    const int length = snprintf(expected, sizeof(expected),
        "J{\"protocol\":1,\"event\":\"subscribed\",\"session\":\"%016llx\"}",
        static_cast<unsigned long long>(out->session));
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(KODI_SUBSCRIBER_TIMEOUT_SECONDS);
    while (uri_active(out)) {
        int fd;
        { std::lock_guard<std::mutex> guard(transport_lock); fd = transport_fd; }
        const int remaining = remaining_ms(deadline);
        if (fd < 0 || !remaining) return false;
        const int readable = uri_poll_feedback(out, fd, remaining);
        if (readable < 0) return false;
        if (!readable) continue;
        const int accepted = uri_feedback(fd, expected, static_cast<size_t>(length));
        if (accepted) return accepted > 0;
    }
    return false;
}

bool uri_set_state(Output *out, GstState state) {
    std::lock_guard<std::mutex> guard(out->control_lock);
    if (!uri_active(out)) return false;
    return gst_element_set_state(out->pipeline, state) != GST_STATE_CHANGE_FAILURE;
}

void uri_state(Output *out) {
    std::lock_guard<std::mutex> guard(out->control_lock);
    if (!uri_active(out)) return;
    gst_element_set_state(out->pipeline,
        out->subscribed && !out->paused ? GST_STATE_PLAYING : GST_STATE_PAUSED);
}

bool uri_paused(Output *out) {
    GstState state;
    const GstStateChangeReturn result = gst_element_get_state(
        out->pipeline, &state, nullptr, 8 * GST_SECOND);
    return result != GST_STATE_CHANGE_FAILURE && result != GST_STATE_CHANGE_ASYNC &&
        state == GST_STATE_PAUSED;
}

bool uri_complete_bootstrap(Output *out) {
    if (out->bootstrap_ready) return true;
    // Retain a bounded joinable prefix, then stop the source clock again.
    if (!uri_set_state(out, GST_STATE_PLAYING)) return false;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(8);
    while (!out->bootstrap_ready && uri_active(out)) {
        const int remaining = remaining_ms(deadline);
        if (!remaining || !uri_wait_wake(out, remaining)) return false;
    }
    if (!uri_set_state(out, GST_STATE_PAUSED)) return false;
    return uri_paused(out) && out->bootstrap_ready;
}

bool uri_preroll(Output *out, double start_position) {
    if (!uri_paused(out)) {
        if (uri_active(out)) fail_output(out, "preroll_timeout");
        return false;
    }
    if (!uri_active(out)) return false;
    if (start_position <= 0) return true;
    // Suppress the initial zero-position preroll; seek owns this fresh nonce.
    out->priming = false;
    if (!gst_element_seek_simple(out->pipeline, GST_FORMAT_TIME,
            static_cast<GstSeekFlags>(GST_SEEK_FLAG_FLUSH | GST_SEEK_FLAG_KEY_UNIT),
            static_cast<gint64>(start_position * GST_SECOND))) {
        fail_output(out, "seek_unavailable");
        return false;
    }
    if (!uri_paused(out)) {
        if (uri_active(out)) fail_output(out, "seek_preroll_timeout");
        return false;
    }
    return uri_active(out);
}

void uri_play_subscriber(Output *out) {
    if (!uri_wait_subscriber(out)) {
        if (uri_active(out)) fail_output(out, "subscriber_timeout");
        return;
    }
    out->subscribed = true;
    uri_state(out);
    while (uri_active(out)) {
        if (!uri_wait_wake(out, -1)) {
            fail_output(out, "subscriber_lifetime");
            return;
        }
    }
}

void uri_worker(Output *out, double start_position) {
    bool ready = uri_preroll(out, start_position);
    if (ready && uri_active(out)) {
        ready = uri_complete_bootstrap(out);
        if (!ready && uri_active(out)) fail_output(out, "bootstrap_timeout");
    }
    if (ready && uri_active(out)) {
        out->ready = true;
        uri_play_subscriber(out);
    }
    std::lock_guard<std::mutex> guard(out->control_lock);
    gst_element_set_state(out->pipeline, GST_STATE_NULL);
}

void uri_element_added(GstBin *, GstBin *, GstElement *element, gpointer opaque) {
    if (kodi_uri_element_allowed(element)) return;
    // The bin has just acquired this child and has not activated it. In
    // particular, do not let legacy adaptive demuxers start a private fetcher.
    gst_element_set_locked_state(element, TRUE);
    fail_output(static_cast<Output *>(opaque), "uri_element_rejected");
}

bool create_uri_pipeline(const char *uri, double start_position) {
    if (!init_gstreamer()) return false;
    GError *error = nullptr;
    if (!kodi_uri_policy_init()) {
        g_printerr("stage=kodi_media_failure reason=uri_policy_unavailable\n");
        return false;
    }
    std::unique_ptr<Output> out(new Output());
    if (getrandom(&out->session, sizeof(out->session), 0) != sizeof(out->session))
        return false;
    out->hls = true;
    out->flv = use_framed_flv;
    out->paused = paused;
    out->priming = start_position > 0;
    out->start_position = start_position;
    out->wake_fd = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    if (out->wake_fd < 0) return false;
    const char *launch = out->flv ?
        "flvmux name=mux streamable=true enforce-increasing-timestamps=false skip-backwards-streams=false "
        "! appsink name=output emit-signals=true sync=true max-buffers=8" :
        "mpegtsmux name=mux alignment=7 pat-interval=9000 pmt-interval=9000 "
        "! appsink name=output emit-signals=true sync=true max-buffers=8";
    GstElement *pipeline = gst_parse_launch(launch, &error);
    GstElement *source = gst_element_factory_make("urisourcebin", "uri_source");
    if (!pipeline || error || !source) {
        if (error) g_error_free(error);
        if (pipeline) gst_object_unref(pipeline);
        if (source) gst_object_unref(source);
        return false;
    }
    media.pipeline = pipeline;
    media.output = std::move(out);
    media.sink = gst_bin_get_by_name(GST_BIN(pipeline), "output");
    media.bus = gst_element_get_bus(pipeline);
    g_signal_connect(pipeline, "deep-element-added", G_CALLBACK(uri_element_added),
                     media.output.get());
    gst_bin_add(GST_BIN(pipeline), source);
    media.uri_source = GST_ELEMENT(gst_object_ref(source));
    media.output->pipeline = pipeline;
    media.output->mux = gst_bin_get_by_name(GST_BIN(pipeline), "mux");
    g_object_set(source, "uri", uri, "parse-streams", TRUE,
        "buffer-size", 2097152, "buffer-duration", static_cast<gint64>(2 * GST_SECOND),
        "use-buffering", TRUE, nullptr);
    g_signal_connect(source, "source-setup", G_CALLBACK(uri_source_setup), media.output.get());
    g_signal_connect(source, "pad-added", G_CALLBACK(uri_pad_added), media.output.get());
    g_signal_connect(media.sink, "new-preroll", G_CALLBACK(new_preroll), media.output.get());
    g_signal_connect(media.sink, "new-sample", G_CALLBACK(new_sample), media.output.get());
    gst_bus_set_sync_handler(media.bus, bus_message, media.output.get(), nullptr);
    gst_object_unref(media.output->mux); // pipeline retains the borrowed reference
    if (!install_flv_output(media.output.get(), media.sink)) {
        stop_media();
        return false;
    }
    if (gst_element_set_state(pipeline, GST_STATE_PAUSED) == GST_STATE_CHANGE_FAILURE) {
        stop_media();
        return false;
    }
    media.uri_worker = std::thread(uri_worker, media.output.get(), start_position);
    return true;
}

bool push(GstElement *source, const unsigned char *data, size_t length,
          uint64_t timestamp, uint64_t duration) {
    if (!source || timestamp < media.origin || media.output->failed) return false;
    guint64 queued = 0;
    g_object_get(source, "current-level-bytes", &queued, nullptr);
    if (queued + length > KODI_MAX_INPUT_BYTES) {
        g_printerr("stage=kodi_input_failure reason=queue_limit source_role=%s queued_bytes=%llu bytes=%zu\n",
                   source_role(GST_OBJECT(source)), static_cast<unsigned long long>(queued), length);
        media.output->failed = true;
        end_output(media.output.get());
        return false;
    }
    GstBuffer *buffer = gst_buffer_new_allocate(nullptr, length, nullptr);
    if (!buffer) return false;
    gst_buffer_fill(buffer, 0, data, length);
    GST_BUFFER_PTS(buffer) = timestamp - media.origin;
    GST_BUFFER_DTS(buffer) = timestamp - media.origin;
    if (duration) GST_BUFFER_DURATION(buffer) = duration;
    const GstFlowReturn result = gst_app_src_push_buffer(GST_APP_SRC(source), buffer);
    if (result != GST_FLOW_OK && !media.output->cancelled &&
            !media.output->input_failure_reported.exchange(true))
        g_printerr("stage=kodi_input_failure reason=flow source_role=%s flow=%s flow_code=%d\n",
                   source_role(GST_OBJECT(source)), safe_flow_name(result), static_cast<int>(result));
    return result == GST_FLOW_OK;
}

void save_parameter_set(std::vector<unsigned char> &target,
                        const unsigned char *data, size_t length) {
    if (length < 2 || length > KODI_MAX_PARAMETER_SET) return;
    target.assign({0, 0, 0, 1});
    target.insert(target.end(), data, data + length);
}

bool inspect_video(const unsigned char *data, size_t length) {
    bool idr = false;
    size_t begin = nal_start(data, length, 0);
    while (begin < length) {
        size_t next = nal_start(data, length, begin + 1);
        size_t end = next;
        if (next < length) {
            end = next - 3;
            if (end > begin && data[end - 1] == 0) --end;
        }
        const unsigned char type = data[begin] & 0x9f;
        if (type == 7) save_parameter_set(sps, data + begin, end - begin);
        if (type == 8) save_parameter_set(pps, data + begin, end - begin);
        if (type == 5 && end > begin + 1) idr = true;
        begin = next;
    }
    return idr;
}

bool input_valid(const unsigned char *data, int length) {
    return data && length > 0 && static_cast<size_t>(length) <= KODI_MAX_INPUT_BYTES;
}

void change_pause(bool value) {
    paused = value;
    if (!media.output) return;
    media.output->paused = value;
    std::lock_guard<std::mutex> guard(transport_lock);
    if (media.output->started && !media.output->ended)
        send_event(media.output.get(), value ? "pause" : "resume");
}
}

int kodi_renderer_init(const char *socket_path) {
    return kodi_renderer_init(socket_path, false);
}

int kodi_renderer_init(const char *socket_path, bool framed_flv) {
    std::lock_guard<std::mutex> state_guard(state_lock);
    stop_media(true);
    cancel_retired_uri();
    std::lock_guard<std::mutex> guard(transport_lock);
    close_transport();
    sockaddr_un address {};
    address.sun_family = AF_UNIX;
    if (!socket_path || strlen(socket_path) >= sizeof(address.sun_path)) return -1;
    if (!private_socket(socket_path)) return -1;
    memcpy(address.sun_path, socket_path, strlen(socket_path) + 1);
    const int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -1;
    if (connect(fd, reinterpret_cast<sockaddr *>(&address), sizeof(address)) != 0) {
        close(fd);
        return -1;
    }
    ucred peer {};
    socklen_t peer_size = sizeof(peer);
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &peer_size) != 0
            || peer.uid != getuid()) {
        close(fd);
        return -1;
    }
    transport_fd = fd;
    use_framed_flv = framed_flv;
    pipeline_failures = 0;
    const char hello[] = "J{\"event\":\"idle\",\"protocol\":1}";
    return send_packet(hello, sizeof(hello) - 1, "idle") ? 0 : -1;
}

void kodi_renderer_audio_format(unsigned char compression, unsigned short samples) {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && media.output->hls) return;
    const unsigned char supported = compression == 4 || compression == 8 ? compression : 0;
    // Initial audio SETUP may follow video. Only replacing an existing format
    // needs a new decoder/session; unknown -> supported keeps the video GOP.
    if (audio_ct && supported != audio_ct) stop_media();
    audio_ct = supported;
    audio_samples = samples ? samples : (audio_ct == 8 ? 480 : 1024);
}

int kodi_renderer_video_codec(bool h264) {
    std::lock_guard<std::mutex> guard(state_lock);
    // Codec negotiation alone cannot supersede an active URI session.
    if (media.output && media.output->hls && !media.output->eos && !media.output->failed)
        return h264 ? 0 : -1;
    if (h264 && video_allowed && !(media.output && media.output->hls)) return 0;
    hls_uri.clear();
    hls_terminal = false;
    stop_media(true);
    cancel_retired_uri();
    video_allowed = h264;
    waiting_keyframe = true;
    paused = false;
    sps.clear();
    pps.clear();
    return h264 ? 0 : -1;
}

void kodi_renderer_video(const unsigned char *data, int length, uint64_t timestamp) {
    if (!input_valid(data, length)) return;
    std::lock_guard<std::mutex> guard(state_lock);
    if (!video_allowed || paused) return;
    // Teardown belongs on the upstream callback thread, never the streaming
    // bus callback. Retain negotiated parameters and recover at the next IDR.
    if (!recover_failed_pipeline() || !transport_available()) return;
    const bool idr = inspect_video(data, static_cast<size_t>(length));
    if (sps.empty() || pps.empty() || (waiting_keyframe && !idr)) return;
    if (!timestamp) return;
    if (!media.pipeline && !create_pipeline(timestamp)) {
        allow_pipeline_recovery();
        return;
    }
    if (timestamp < media.last_video || media.output->failed) return;
    waiting_keyframe = false;
    media.last_video = timestamp;
    if (idr) {
        std::vector<unsigned char> framed(sps);
        framed.insert(framed.end(), pps.begin(), pps.end());
        framed.insert(framed.end(), data, data + length);
        push(media.video, framed.data(), framed.size(), timestamp, 0);
    } else {
        push(media.video, data, static_cast<size_t>(length), timestamp, 0);
    }
}

void kodi_renderer_audio(const unsigned char *data, int length, uint64_t timestamp,
                         unsigned char compression) {
    if (!input_valid(data, length)) return;
    std::lock_guard<std::mutex> guard(state_lock);
    if (!media.audio || paused || waiting_keyframe || compression != audio_ct) return;
    if (timestamp < media.origin || timestamp < media.last_audio) return;
    if (media.first_audio) {
        const bool adts = length > 1 && data[0] == 0xff && (data[1] & 0xf6) == 0xf0;
        set_audio_caps(adts);
        g_printerr("stage=kodi_audio_input codec_ct=%u samples=%u framing=%s\n",
                   static_cast<unsigned>(audio_ct), static_cast<unsigned>(audio_samples),
                   adts ? "adts" : "raw");
        media.first_audio = false;
    }
    media.last_audio = timestamp;
    push(media.audio, data, static_cast<size_t>(length), timestamp,
         static_cast<uint64_t>(audio_samples) * GST_SECOND / 44100);
}

void kodi_renderer_pause() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && media.output->hls) return;
    change_pause(true);
}

void kodi_renderer_resume() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && media.output->hls) return;
    waiting_keyframe = true;
    change_pause(false);
}

void kodi_renderer_flush() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && media.output->hls) return;
    // A flush is not an ownership release. Resume only from the next IDR.
    waiting_keyframe = true;
}

void kodi_renderer_end() {
    std::lock_guard<std::mutex> guard(state_lock);
    stop_media(true);
    cancel_retired_uri();
    video_allowed = false;
    pipeline_failures = 0;
    hls_uri.clear();
    hls_terminal = true;
    audio_ct = 0;
    paused = false;
    sps.clear();
    pps.clear();
}


void kodi_renderer_mirror_end() {
    std::lock_guard<std::mutex> guard(state_lock);
    // Late RTP teardown during the AirPlay handover belongs to the old mirror.
    if (media.output && media.output->hls) return;
    stop_media();
    pipeline_failures = 0;
    video_allowed = false;
    paused = false;
    audio_ct = 0;
    audio_samples = 0;
    waiting_keyframe = true;
    sps.clear();
    pps.clear();
}

bool kodi_renderer_hls_play(const char *uri, double position) {
    if (!uri || strlen(uri) > 16384 || strpbrk(uri, "\r\n") ||
            !(g_str_has_prefix(uri, "http://") || g_str_has_prefix(uri, "https://")) ||
            !std::isfinite(position) || position < 0 || position > 7 * 86400)
        return false;
    std::lock_guard<std::mutex> guard(state_lock);
    stop_media(true);
    cancel_retired_uri();
    video_allowed = false;
    paused = false;
    // URI playback has its own encoded caps; retire the prior mirror format.
    audio_ct = 0;
    audio_samples = 0;
    hls_terminal = false;
    hls_uri = uri;
    if (!transport_available() || !create_uri_pipeline(uri, position)) {
        hls_terminal = true;
        return false;
    }
    return true;
}

void kodi_renderer_hls_seek(double position) {
    if (!std::isfinite(position) || position < 0 || position > 7 * 86400) return;
    std::lock_guard<std::mutex> guard(state_lock);
    if (!media.output || !media.output->hls || hls_uri.empty()) return;
    stop_media(true);
    cancel_retired_uri();
    hls_terminal = !create_uri_pipeline(hls_uri.c_str(), position);
}

void kodi_renderer_hls_rate(double rate) {
    if (rate != 0.0 && rate != 1.0) return;
    std::lock_guard<std::mutex> guard(state_lock);
    if (!media.output || !media.output->hls) return;
    change_pause(rate == 0.0);
    if (media.output->ready) uri_state(media.output.get());
}

void kodi_renderer_hls_cleanup() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && !media.output->hls) return;
    // Playback-info terminal cleanup must leave already emitted EOF drainable.
    stop_media();
    hls_uri.clear();
    hls_terminal = true;
    paused = false;
}

void kodi_renderer_hls_stop() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (media.output && !media.output->hls) return;
    stop_media(true);
    cancel_retired_uri();
    hls_uri.clear();
    hls_terminal = true;
    paused = false;
}


double uri_time(GstElement *pipeline, bool position, double fallback) {
    gint64 value = 0;
    const gboolean valid = position ?
        gst_element_query_position(pipeline, GST_FORMAT_TIME, &value) :
        gst_element_query_duration(pipeline, GST_FORMAT_TIME, &value);
    return valid && value >= 0 ? static_cast<double>(value) / GST_SECOND : fallback;
}

void uri_seek_range(GstElement *pipeline, KodiPlaybackInfo *info) {
    GstQuery *query = gst_query_new_seeking(GST_FORMAT_TIME);
    if (gst_element_query(pipeline, query)) {
        gboolean seekable = FALSE;
        gint64 begin = 0, end = 0;
        gst_query_parse_seeking(query, nullptr, &seekable, &begin, &end);
        if (seekable && begin >= 0 && end > begin) {
            info->seek_start = static_cast<double>(begin) / GST_SECOND;
            info->seek_duration = static_cast<double>(end - begin) / GST_SECOND;
        }
    }
    gst_query_unref(query);
}

KodiPlaybackInfo kodi_renderer_hls_info() {
    std::lock_guard<std::mutex> guard(state_lock);
    KodiPlaybackInfo info {};
    info.position = -1;
    info.buffer_empty = true;
    if (!media.output || !media.output->hls) {
        if (hls_terminal) info.duration = -1;
        return info;
    }
    Output *out = media.output.get();
    if (out->eos || out->failed) {
        info.duration = -1;
        return info;
    }
    info.duration = uri_time(media.pipeline, false, 0);
    if (out->ready) info.position = uri_time(media.pipeline, true, -1);
    if (!out->subscribed && out->ready) info.position = out->start_position;
    info.ready = out->ready && out->started;
    info.buffer_empty = !info.ready;
    info.buffer_full = info.ready;
    info.rate = out->subscribed && !out->paused ? 1.0f : 0.0f;
    uri_seek_range(media.pipeline, &info);
    return info;
}

void kodi_renderer_destroy() {
    kodi_renderer_end();
    std::lock_guard<std::mutex> guard(transport_lock);
    close_transport();
}

#ifdef HA_KODI_FIXTURE

int kodi_renderer_fixture_bootstrap() {
    std::lock_guard<std::mutex> guard(transport_lock);
    const int buffer_size = 32768;
    if (setsockopt(transport_fd, SOL_SOCKET, SO_SNDBUF, &buffer_size,
                   sizeof(buffer_size)) != 0) return 10;
    Output out;
    out.session = 42;
    std::vector<unsigned char> prefix(188 * 3072, 0x55);
    for (size_t i = 0; i < prefix.size(); i += 188) prefix[i] = 0x47;
    if (!send_ts(&out, prefix.data(), prefix.size())) return 11;
    return 0;
}

static guint32 fixture_flv_time(const std::vector<unsigned char> &tag) {
    return flv_u24(tag.data() + 4) | (static_cast<guint32>(tag[7]) << 24);
}

static bool fixture_flv_stamp(Output *out, bool video, gint64 pts, gint64 dts,
                               std::vector<unsigned char> *tag) {
    (video ? out->flv_video : out->flv_audio).push_back({pts, dts, 1});
    return flv_media_stamp(out, tag, video);
}

static bool fixture_flv_order(bool audio_first) {
    Output out;
    out.hls = true;
    out.audio_ct = 4; // A declared audio track need not already have a buffer.
    std::vector<unsigned char> video(21), audio(18);
    bool okay;
    if (audio_first) {
        okay = fixture_flv_stamp(&out, false, 0, 0, &audio) &&
            fixture_flv_stamp(&out, true, 300, 350, &video);
    } else {
        okay = fixture_flv_stamp(&out, true, 300, 350, &video) &&
            fixture_flv_stamp(&out, false, 0, 0, &audio);
    }
    return okay && out.flv_origin_ms == 0 && fixture_flv_time(video) == 350 &&
        fixture_flv_time(audio) == 0 && flv_u24(video.data() + 13) == 0xffffce;
}

static bool fixture_flv_negative_preroll() {
    Output out;
    out.hls = true;
    std::vector<unsigned char> video(21), audio(18);
    // The mux already has this real video buffer when it emits leading audio.
    out.flv_video.push_back({0, -67, 1});
    if (!fixture_flv_stamp(&out, false, 0, 0, &audio) ||
            !flv_media_stamp(&out, &video, true)) return false;
    return out.flv_origin_ms == -67 && fixture_flv_time(video) == 0 &&
        fixture_flv_time(audio) == 67 && flv_u24(video.data() + 13) == 67;
}

static bool fixture_flv_unseen_earlier_timestamp() {
    Output out;
    out.hls = true;
    std::vector<unsigned char> video(21), audio(18);
    if (!fixture_flv_stamp(&out, true, 350, 350, &video)) return false;
    return !fixture_flv_stamp(&out, false, -1, -1, &audio) &&
        out.flv_origin_ms == 0 && out.flv_audio.size() == 1;
}

static bool fixture_flv_seek_segment(GstClockTime base) {
    GstSegment source, running;
    gst_segment_init(&source, GST_FORMAT_TIME);
    source.start = source.time = source.position = 3 * GST_SECOND;
    source.stop = source.duration = 6 * GST_SECOND;
    source.base = base;
    if (!flv_running_segment(&source, &running)) return false;
    const GstClockTime sample = base + GST_SECOND / 2;
    return running.start == base && running.stop == base + 3 * GST_SECOND &&
        running.position == base && running.time == 3 * GST_SECOND &&
        gst_segment_to_running_time(&running, GST_FORMAT_TIME, sample) == sample &&
        gst_segment_to_stream_time(&running, GST_FORMAT_TIME, sample) ==
            3 * GST_SECOND + GST_SECOND / 2;
}

// Pure state checks call the actual timestamp/segment functions; no pipeline or
// media buffer is created, decoded, rendered or sent through the private socket.
int kodi_renderer_fixture_flv_clock() {
    if (gst_is_initialized()) return 20;
    if (!fixture_flv_order(false)) return 21;
    if (!fixture_flv_order(true)) return 22;
    if (!fixture_flv_negative_preroll()) return 23;
    if (!fixture_flv_unseen_earlier_timestamp()) return 24;
    if (!fixture_flv_seek_segment(0)) return 25;
    if (!fixture_flv_seek_segment(GST_SECOND / 4)) return 26;
    return gst_is_initialized() ? 27 : 0;
}

// The test target posts a genuine bus error; this entry is absent from UxPlay.
void kodi_renderer_fixture_pipeline_error() {
    std::lock_guard<std::mutex> guard(state_lock);
    if (!media.pipeline) return;
    GError *error = g_error_new_literal(GST_STREAM_ERROR, GST_STREAM_ERROR_FAILED,
                                      "Bounded codec fixture pipeline failure");
    gst_element_post_message(media.pipeline,
        gst_message_new_error(GST_OBJECT(media.pipeline), error, "fixture"));
    g_error_free(error);
}
#endif
