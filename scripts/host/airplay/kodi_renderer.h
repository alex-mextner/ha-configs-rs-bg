// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 alex-mextner
#ifndef HA_KODI_RENDERER_H
#define HA_KODI_RENDERER_H
#include <cstdint>
int kodi_renderer_init(const char *socket_path);
int kodi_renderer_init(const char *socket_path, bool framed_flv);
void kodi_renderer_destroy();
void kodi_renderer_audio_format(unsigned char compression, unsigned short samples);
int kodi_renderer_video_codec(bool h264);
void kodi_renderer_video(const unsigned char *data, int length, uint64_t remote_ns);
void kodi_renderer_audio(const unsigned char *data, int length, uint64_t remote_ns,
                         unsigned char compression);
void kodi_renderer_pause();
void kodi_renderer_resume();
void kodi_renderer_flush();
void kodi_renderer_end();
void kodi_renderer_mirror_end();
struct KodiPlaybackInfo {
    double duration, position, seek_start, seek_duration;
    float rate;
    bool ready, buffer_empty, buffer_full;
};
bool kodi_renderer_hls_play(const char *uri, double position);
void kodi_renderer_hls_seek(double position);
void kodi_renderer_hls_rate(double rate);
void kodi_renderer_hls_stop();
void kodi_renderer_hls_cleanup();
KodiPlaybackInfo kodi_renderer_hls_info();
#ifdef HA_KODI_FIXTURE
int kodi_renderer_fixture_bootstrap();
int kodi_renderer_fixture_flv_clock();
void kodi_renderer_fixture_pipeline_error();
#endif
#endif
