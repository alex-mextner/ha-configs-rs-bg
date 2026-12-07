// SPDX-License-Identifier: GPL-3.0-or-later
// Test-only driver of the actual upstream callbacks, without network clients.
#define main upstream_main
#include "uxplay.cpp"
#undef main
#include <gst/gst.h>
#include "kodi_uri_policy.h"
#include <fstream>
#include <vector>

static unsigned char fixture_audio_ct = 4;
static unsigned long fixture_delay_us = 3000;

static uint64_t fixture_uint(const unsigned char *bytes, size_t count) {
    uint64_t value = 0;
    for (size_t i = 0; i < count; ++i) value = (value << 8) | bytes[i];
    return value;
}

static void fixture_push(unsigned char kind, uint64_t pts,
                         std::vector<unsigned char> &payload) {
    if (kind == 1) {
        video_decode_struct packet {};
        packet.data = payload.data();
        packet.data_len = static_cast<int>(payload.size());
        packet.nal_count = 1;
        packet.ntp_time_remote = pts;
        packet.ntp_time_local = pts;
        video_process(nullptr, nullptr, &packet);
    } else if (kind == 2) {
        audio_decode_struct packet {};
        packet.data = payload.data();
        packet.data_len = static_cast<int>(payload.size());
        packet.ct = fixture_audio_ct;
        packet.ntp_time_remote = pts;
        packet.ntp_time_local = pts;
        audio_process(nullptr, nullptr, &packet);
    } else if (kind == 3) {
        g_usleep(200000);
        video_pause(nullptr);
    } else if (kind == 4) {
        video_resume(nullptr);
    } else if (kind == 5) {
        video_flush(nullptr);
    } else if (kind == 6) {
        g_usleep(200000);
        kodi_renderer_fixture_pipeline_error();
    } else if (kind == 7) {
        unsigned char compression = fixture_audio_ct;
        unsigned short samples = compression == 8 ? 480 : 1024;
        bool screen = true, media = false;
        uint64_t format = 0;
        audio_get_format(nullptr, &compression, &samples, &screen, &media, &format);
    } else if (kind == 8) {
        video_set_codec(nullptr, VIDEO_CODEC_H264);
    } else if (kind == 9) {
        open_connections = 1;
        conn_destroy(nullptr);
        video_set_codec(nullptr, VIDEO_CODEC_H264);
    } else if (kind == 10) {
        fixture_audio_ct = 8;
    }
}

static int fixture_replay(const char *path, bool only_audio) {
    std::ifstream input(path, std::ios::binary);
    unsigned char header[13];
    while (input.read(reinterpret_cast<char *>(header), sizeof(header))) {
        const size_t length = static_cast<size_t>(fixture_uint(header + 9, 4));
        if (length > 2 * 1024 * 1024) return 5;
        std::vector<unsigned char> payload(length);
        if (!input.read(reinterpret_cast<char *>(payload.data()), length)) return 6;
        if (!(only_audio && header[0] != 2))
            fixture_push(header[0], fixture_uint(header + 1, 8), payload);
        g_usleep(fixture_delay_us);
    }
    return 0;
}

static int fixture_hls_handover(int argc, char **argv) {
    if (argc != 5) return 8;
    on_video_play(nullptr, argv[4], 0.0f);
    // These belong to the superseded mirror and may arrive after /play.
    video_reset(nullptr, RESET_TYPE_RTP_TO_HLS_TEARDOWN);
    video_set_codec(nullptr, VIDEO_CODEC_H264);
    video_pause(nullptr);
    video_resume(nullptr);
    video_flush(nullptr);
    open_connections = 1;
    conn_destroy(nullptr);
    unsigned char compression = 8;
    unsigned short samples_per_frame = 480;
    bool screen = true, media = false;
    uint64_t format = 0;
    audio_get_format(nullptr, &compression, &samples_per_frame,
                     &screen, &media, &format);
    bool finished = false;
    for (unsigned i = 0; i < 300; ++i) {
        const KodiPlaybackInfo info = kodi_renderer_hls_info();
        if (info.duration == -1) { finished = true; break; }
        g_usleep(50000);
    }
    kodi_renderer_hls_cleanup();
    g_usleep(200000);
    on_video_stop(nullptr);
    kodi_renderer_destroy();
    return finished ? 0 : 9;
}

static bool fixture_initial_audio(const std::string &mode) {
    return mode != "late_audio" && mode != "late_eld" &&
        mode != "video_only" && mode != "video_only_live" &&
        mode != "video_only_burst" && mode != "video_only_kodi";
}

static int fixture_finish(const std::string &mode, bool only_audio, int argc, char **argv) {
    if (mode == "hls_handover") return fixture_hls_handover(argc, argv);
    if (mode == "video_only_live") g_usleep(12000000);
    if (mode == "video_only_kodi") g_usleep(25000000);
    if (mode == "video_only_burst") g_usleep(3000000);
    g_usleep(500000);
    if (only_audio && gst_is_initialized()) return 7;
    open_connections = 1;
    conn_destroy(nullptr);
    kodi_renderer_destroy();
    return 0;
}

static bool fixture_guard_mode(const std::string &mode, const char *path, int *result) {
    if (mode == "bootstrap_backpressure")
        *result = kodi_renderer_fixture_bootstrap();
    else if (mode == "uri_policy")
        *result = kodi_uri_policy_fixture(path);
    else if (mode == "clock_guards")
        *result = kodi_renderer_fixture_flv_clock();
    else
        return false;
    return true;
}

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) return 2;
    kodi_socket = argv[1];
    use_audio = false;
    use_video = false;
    std::string mode(argv[3]);
    const bool framed_flv = mode.rfind("flv_", 0) == 0;
    if (framed_flv) mode.erase(0, 4);
    if (kodi_renderer_init(argv[1], framed_flv) != 0) return 3;
    int guard_result;
    if (fixture_guard_mode(mode, argv[2], &guard_result)) return guard_result;
    fixture_audio_ct = (mode == "eld" || mode == "late_eld") ? 8 : 4;
    if (mode == "delayed_join") fixture_delay_us = 5000;
    // Full-HD input follows its real 30 fps cadence; each IDR still bursts into IPC.
    if (mode == "video_only_burst") fixture_delay_us = 33333;
    unsigned char compression = fixture_audio_ct;
    unsigned short samples_per_frame = compression == 8 ? 480 : 1024;
    bool screen = true, media = false;
    uint64_t format = 0;
    if (fixture_initial_audio(mode))
        audio_get_format(nullptr, &compression, &samples_per_frame, &screen, &media, &format);
    const bool only_audio = mode == "audio";
    if (!only_audio && video_set_codec(nullptr, VIDEO_CODEC_H264) != 0) return 4;
    const int replay = fixture_replay(argv[2], only_audio);
    if (replay) return replay;
    return fixture_finish(mode, only_audio, argc, argv);
}
