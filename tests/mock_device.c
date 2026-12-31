// Stand-ins for libdrm, SDL2 and SDL2_ttf, for running smz3/device.py on a Mac: two DSI panels on
// a plain file, software surfaces, CoreText for the letters.
//   clang -dynamiclib -framework CoreText -framework CoreGraphics -framework CoreFoundation
//         -I LIBDRM_HEADERS -o mock.dylib mock_device.c
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include "xf86drmMode.h"        // the real header: device.py's structures are checked against it

static int W, H, leased, shown[2];
static uint32_t scan[2];
static FILE *lg(void) { static FILE *f; if (!f) { f = fopen(getenv("MOCK_LOG"), "w"); setvbuf(f, 0, _IONBF, 0); } return f; }
#define NEW(T) ((T *)calloc(1, sizeof(T)))
static uint32_t *ids(int n, ...) { va_list a; va_start(a, n); uint32_t *r = calloc(n, 4); for (int i = 0; i < n; i++) r[i] = va_arg(a, int); va_end(a); return r; }

drmModeResPtr drmModeGetResources(int fd) {
  sscanf(getenv("MOCK_SIZE"), "%dx%d", &W, &H);
  drmModeRes *r = NEW(drmModeRes);
  r->count_crtcs = 2; r->crtcs = ids(2, 71, 85); r->count_connectors = 3; r->connectors = ids(3, 200, 201, 202);
  return r;
}
drmModeConnectorPtr drmModeGetConnector(int fd, uint32_t id) {
  drmModeConnector *c = NEW(drmModeConnector);
  c->connector_id = id; c->connector_type = id == 200 ? 11 : 16; c->connector_type_id = id == 200 ? 1 : id - 200;
  c->connection = id == 200 ? 2 : 1; c->count_modes = 2; c->modes = calloc(2, sizeof(drmModeModeInfo));
  c->modes[0].hdisplay = 320; c->modes[0].vdisplay = 200;
  c->modes[1].hdisplay = W; c->modes[1].vdisplay = H; c->modes[1].type = 1 << 3;
  c->count_encoders = 1; c->encoders = ids(1, 300 + id - 200);
  return c;
}
drmModeEncoderPtr drmModeGetEncoder(int fd, uint32_t id) {
  drmModeEncoder *e = NEW(drmModeEncoder); e->encoder_id = id; e->possible_crtcs = 3; return e;
}
drmModePlaneResPtr drmModeGetPlaneResources(int fd) {
  drmModePlaneRes *r = NEW(drmModePlaneRes); r->count_planes = 4; r->planes = ids(4, 31, 32, 33, 34); return r;
}
drmModePlanePtr drmModeGetPlane(int fd, uint32_t id) {
  drmModePlane *p = NEW(drmModePlane); p->plane_id = id;
  p->possible_crtcs = id == 31 || id == 33 ? 1 : 2; p->crtc_id = id == 31 ? 71 : id == 32 ? 85 : 0; p->fb_id = id < 33;
  return p;
}
drmModeObjectPropertiesPtr drmModeObjectGetProperties(int fd, uint32_t id, uint32_t type) {
  drmModeObjectProperties *p = NEW(drmModeObjectProperties); p->count_props = 2; p->props = ids(2, 1, 2);
  p->prop_values = calloc(2, 8); p->prop_values[0] = 99; p->prop_values[1] = id < 33; return p;
}
drmModePropertyPtr drmModeGetProperty(int fd, uint32_t id) {
  drmModePropertyRes *p = NEW(drmModePropertyRes); p->prop_id = id; strcpy(p->name, id == 1 ? "zpos" : "type"); return p;
}
#define FREE(n, T) void n(T p) { free(p); }
FREE(drmModeFreeResources, drmModeResPtr) FREE(drmModeFreeConnector, drmModeConnectorPtr)
FREE(drmModeFreeEncoder, drmModeEncoderPtr) FREE(drmModeFreePlaneResources, drmModePlaneResPtr)
FREE(drmModeFreePlane, drmModePlanePtr) FREE(drmModeFreeObjectProperties, drmModeObjectPropertiesPtr)
FREE(drmModeFreeProperty, drmModePropertyPtr)
int drmSetClientCap(int fd, uint64_t c, uint64_t v) { return 0; }
int drmSetMaster(int fd) { return 0; }
int drmDropMaster(int fd) { fprintf(lg(), "drop\n"); return 0; }
int drmIoctl(int fd, unsigned long n, void *arg) {
  static uint32_t next = 1;
  uint32_t *a = arg;
  if (n == DRM_IOCTL_MODE_CREATE_DUMB) {
    struct drm_mode_create_dumb *c = arg;
    c->handle = next++; c->pitch = (c->width * 4 + 255) & ~255u; c->size = (c->pitch * c->height + 16383) & ~16383ull;
    fprintf(lg(), "dumb %d %ux%u pitch %u\n", c->handle, c->width, c->height, c->pitch); return 0;
  }
  if (n == DRM_IOCTL_MODE_MAP_DUMB) { struct drm_mode_map_dumb *m = arg; m->offset = (uint64_t)(m->handle - 1) * 0x400000; return 0; }
  fprintf(lg(), "unknown ioctl %lx %u\n", n, a[0]); return -1;
}
int drmModeAddFB2(int fd, uint32_t w, uint32_t h, uint32_t f, const uint32_t b[4], const uint32_t p[4], const uint32_t o[4], uint32_t *id, uint32_t fl) {
  *id = 500 + b[0]; return f == 0x34325258 ? 0 : -1;
}
int drmModeSetCrtc(int fd, uint32_t crtc, uint32_t fb, uint32_t x, uint32_t y, uint32_t *c, int n, drmModeModeInfoPtr m) {
  fprintf(lg(), "crtc %u fb %u connector %u mode %dx%d\n", crtc, fb, c[0], m->hdisplay, m->vdisplay); return 0;
}
int drmModePageFlip(int fd, uint32_t crtc, uint32_t fb, uint32_t fl, void *u) {
  fprintf(lg(), "flip %u fb %u%s\n", crtc, fb, leased && crtc == 85 ? " LEASED" : ""); return 0;
}
int drmModeCreateLease(int fd, const uint32_t *o, int n, int fl, uint32_t *id) {
  fprintf(lg(), "lease"); for (int i = 0; i < n; i++) fprintf(lg(), " %u", o[i]); fprintf(lg(), "\n");
  return open("/dev/null", O_RDWR);
}

typedef struct { uint32_t flags; void *format; int w, h, pitch; void *pixels; void *user; int locked; void *list; struct { int x, y, w, h; } clip; int own, copies; } S;
typedef struct { int x, y, w, h; } R;
static S *mk(int w, int h, int pitch, void *px, uint32_t f) { S *s = NEW(S); s->w = w; s->h = h; s->pitch = pitch; s->pixels = px ? px : calloc(h, pitch); s->own = !px; s->format = (void *)(uintptr_t)f; s->clip.w = w; s->clip.h = h; return s; }
S *SDL_CreateRGBSurfaceWithFormat(uint32_t fl, int w, int h, int d, uint32_t f) { return mk(w, h, w * 4, 0, f); }
S *SDL_CreateRGBSurfaceWithFormatFrom(void *p, int w, int h, int d, int pitch, uint32_t f) { return mk(w, h, pitch, p, f); }
int SDL_SetSurfaceBlendMode(S *s, int m) { s->copies = !m; return 0; }
void SDL_FreeSurface(S *s) { if (s->own) free(s->pixels); free(s); }
int SDL_SetClipRect(S *s, const R *r) {
  R c = {0, 0, s->w, s->h};
  if (r) { int x0 = r->x > 0 ? r->x : 0, y0 = r->y > 0 ? r->y : 0, x1 = r->x + r->w < s->w ? r->x + r->w : s->w, y1 = r->y + r->h < s->h ? r->y + r->h : s->h; c = (R){x0, y0, x1 - x0, y1 - y0}; }
  memcpy(&s->clip, &c, sizeof c); return 1;
}
static int in(S *d, int x, int y) { return x >= d->clip.x && y >= d->clip.y && x < d->clip.x + d->clip.w && y < d->clip.y + d->clip.h; }
static uint32_t *at(S *s, int x, int y) { return (uint32_t *)((char *)s->pixels + y * s->pitch) + x; }
int SDL_FillRect(S *d, const R *r, uint32_t c) {
  R a = r ? *r : (R){0, 0, d->w, d->h};
  for (int y = a.y; y < a.y + a.h; y++) for (int x = a.x; x < a.x + a.w; x++) if (in(d, x, y)) *at(d, x, y) = c;
  return 0;
}
int SDL_FillRects(S *d, const R *r, int n, uint32_t c) { for (int i = 0; i < n; i++) SDL_FillRect(d, r + i, c); return 0; }
static void cut(int *a, int *n, int *b, int *m, int lo, int size) {   // (as SDL's: what is beyond the clip goes, and the rest to whole pixels)
  double k = (double)*m / *n, s0 = *a, s1 = *a + *n, d0 = *b - lo, d1 = d0 + *m;
  if (d0 < 0) { s0 -= d0 / k; d0 = 0; }
  if (d1 > size) { s1 -= (d1 - size) / k; d1 = size; }
  *a = round(s0); *n = round(s1 - s0); *b = lo + round(d0); *m = round(d1 - d0);
}
int SDL_UpperBlitScaled(S *s, const R *sr, S *d, R *dr) {
  R from = {0, 0, s->w, s->h}, to = {0, 0, d->w, d->h}; if (!sr) sr = &from; if (!dr) dr = &to;
  if (sr->w <= 0 || sr->h <= 0 || dr->w <= 0 || dr->h <= 0) return 0;
  from = *sr; to = *dr; sr = &from; dr = &to;
  cut(&from.x, &from.w, &to.x, &to.w, d->clip.x, d->clip.w); cut(&from.y, &from.h, &to.y, &to.h, d->clip.y, d->clip.h);
  if (from.x + from.w > s->w) from.w = s->w - from.x;
  if (from.y + from.h > s->h) from.h = s->h - from.y;
  if (from.w <= 0 || from.h <= 0 || to.w <= 0 || to.h <= 0) return 0;
  for (int y = 0; y < dr->h; y++) for (int x = 0; x < dr->w; x++) {
    if (!in(d, dr->x + x, dr->y + y)) continue;
    uint32_t p = *at(s, sr->x + x * sr->w / dr->w, sr->y + y * sr->h / dr->h);
    if ((uintptr_t)s->format == 0x16762004) p = (p & 0xFF00FF00) | (p & 255) << 16 | (p >> 16 & 255);
    if (s->copies) { *at(d, dr->x + x, dr->y + y) = p; continue; }
    uint32_t a = p >> 24, *o = at(d, dr->x + x, dr->y + y), v = a + (*o >> 24) * (255 - a) / 255;
    for (int k = 16; k >= 0; k -= 8) v = v << 8 | (((p >> k & 255) * a + (*o >> k & 255) * (255 - a)) / 255);
    *o = v;
  }
  return 0;
}
int SDL_SoftStretchLinear(S *s, const R *a, S *d, const R *b) {      // (as SDL's: the four nearest)
  for (int y = 0; y < d->h; y++) for (int x = 0; x < d->w; x++) {
    float u = (x + .5f) * a->w / d->w - .5f, v = (y + .5f) * a->h / d->h - .5f; u = u < 0 ? 0 : u; v = v < 0 ? 0 : v;
    int i = u, j = v, i1 = i + 1 < a->w ? i + 1 : i, j1 = j + 1 < a->h ? j + 1 : j; float p = u - i, q = v - j; uint32_t o = 0;
    for (int k = 24; k >= 0; k -= 8) {
      #define PX(X, Y) (*at(s, a->x + X, a->y + Y) >> k & 255)
      o = o << 8 | (uint32_t)((PX(i, j) * (1 - p) + PX(i1, j) * p) * (1 - q) + (PX(i, j1) * (1 - p) + PX(i1, j1) * p) * q + .5f);
    }
    *at(d, x, y) = o;
  }
  return 0;
}
int SDL_UpperBlit(S *s, const R *sr, S *d, R *dr) { R a = sr ? *sr : (R){0, 0, s->w, s->h}, z = {0, 0, 0, 0}; if (!dr) dr = &z; dr->w = a.w; dr->h = a.h; return SDL_UpperBlitScaled(s, &a, d, dr); }
int TTF_Init(void) { return 0; }
void TTF_SetFontKerning(void *f, int k) {}
void TTF_SetFontHinting(void *f, int k) {}
void *TTF_OpenFont(const char *p, int size) {
  CGDataProviderRef d = CGDataProviderCreateWithFilename(p); if (!d) return 0;
  CGFontRef g = CGFontCreateWithDataProvider(d); return (void *)CTFontCreateWithGraphicsFont(g, size, 0, 0);
}
typedef struct { uint8_t r, g, b, a; } Col;
S *TTF_RenderUTF8_Blended(void *font, const char *t, Col c) {
  CTFontRef f = font; CFStringRef s = CFStringCreateWithCString(0, t, kCFStringEncodingUTF8);
  CGFloat rgba[] = {c.r / 255., c.g / 255., c.b / 255., 1}; float zero = 0;
  CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB(); CGColorRef col = CGColorCreate(cs, rgba);
  CFNumberRef z = CFNumberCreate(0, kCFNumberFloatType, &zero);
  const void *k[] = {kCTFontAttributeName, kCTForegroundColorAttributeName, kCTKernAttributeName}, *v[] = {f, col, z};
  CFDictionaryRef at_ = CFDictionaryCreate(0, k, v, 3, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
  CTLineRef l = CTLineCreateWithAttributedString(CFAttributedStringCreate(0, s, at_));
  int w = CTLineGetTypographicBounds(l, 0, 0, 0) + 1.5, h = CTFontGetAscent(f) + CTFontGetDescent(f) + 1;
  S *o = mk(w, h, w * 4, 0, 0x16362004);
  CGContextRef x = CGBitmapContextCreate(o->pixels, w, h, 8, w * 4, cs, kCGImageAlphaPremultipliedFirst | kCGBitmapByteOrder32Little);
  CGContextSetTextPosition(x, 0, h - CTFontGetAscent(f)); CTLineDraw(l, x); CGContextRelease(x);
  for (int i = 0; i < w * h; i++) { uint32_t *p = (uint32_t *)o->pixels + i; *p = (*p & 0xFF000000) | c.r << 16 | c.g << 8 | c.b; }
  return o;
}

/* ---- sound: what is queued is played by the clock, and written to $MOCK_LOG.pcm as it is heard */
#include <time.h>
typedef struct { int freq; uint16_t format; uint8_t channels, silence; uint16_t samples, padding; uint32_t size; void *callback, *user; } ASpec;
static FILE *pcm; static uint8_t *aq; static size_t aq_n, aq_at; static double aq_t; static int adev, busy, going;
static double anow(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static void aplay(void) {
    size_t n = (size_t)((anow() - aq_t) * 48000) * 4; if (!adev || !n) return; aq_t += n / 4 / 48000.0;
    size_t have = aq_n - aq_at; if (n > have) n = have;
    fwrite(aq + aq_at, 1, n, pcm); aq_at += n;
    memmove(aq, aq + aq_at, aq_n - aq_at); aq_n -= aq_at; aq_at = 0;
}
void mock_busy(int b) { busy = b; }
int SDL_InitSubSystem(uint32_t f) { return f != 0x10; }
void SDL_QuitSubSystem(uint32_t f) {}
const char *SDL_GetError(void) { return busy ? "Device or resource busy" : ""; }
void *SDL_RWFromFile(const char *p, const char *m) { return fopen(p, m); }
static const int AT[89] = {7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,
    209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,
    3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767};
void *SDL_LoadWAV_RW(FILE *f, int close, ASpec *s, uint8_t **buf, uint32_t *len) {
    uint8_t h[60]; fread(h, 1, 60, f); int blocks = *(uint32_t *)(h + 56) / 1024; int16_t *o = malloc(blocks * 1017 * 4); uint8_t b[1024];
    for (int k = 0; k < blocks; k++) { fread(b, 1, 1024, f); for (int c = 0; c < 2; c++) {
        int v = *(int16_t *)(b + c * 4), x = b[c * 4 + 2]; o[(k * 1017) * 2 + c] = v;
        for (int i = 0; i < 1016; i++) { int q = b[8 + (i / 8) * 8 + c * 4 + i % 8 / 2] >> (i % 2 * 4) & 15, st = AT[x], d = st >> 3;
            if (q & 4) d += st; if (q & 2) d += st >> 1; if (q & 1) d += st >> 2; v += q & 8 ? -d : d; v = v > 32767 ? 32767 : v < -32768 ? -32768 : v;
            x += (q & 7) < 4 ? -1 : ((q & 7) - 3) * 2; x = x < 0 ? 0 : x > 88 ? 88 : x; o[(k * 1017 + 1 + i) * 2 + c] = v; } } }
    fclose(f); s->freq = *(uint32_t *)(h + 24); s->format = 0x8010; s->channels = h[22]; *buf = (uint8_t *)o; *len = blocks * 1017 * 4; return s;
}
uint32_t SDL_OpenAudioDevice(const char *n, int cap, const ASpec *want, ASpec *have, int allowed) {
    if (busy || adev) return 0;
    if (!pcm) { char p[600]; snprintf(p, 600, "%s.pcm", getenv("MOCK_LOG")); pcm = fopen(p, "wb"); aq = malloc(1 << 22); }
    fprintf(lg(), "sound opened %d %d %d\n", want->freq, want->channels, want->samples); adev = 2; aq_n = aq_at = 0; aq_t = anow(); return adev;
}
void SDL_PauseAudioDevice(uint32_t d, int p) { aq_t = anow(); }
void SDL_CloseAudioDevice(uint32_t d) { aplay(); fprintf(lg(), "sound closed, %d left\n", (int)(aq_n - aq_at)); adev = going = 0; fflush(pcm); }
int SDL_QueueAudio(uint32_t d, const void *p, uint32_t n) { aplay(); if (!aq_n) { if (going) fprintf(lg(), "sound ran out\n"); aq_t = anow(); } going = 1; memcpy(aq + aq_n, p, n); aq_n += n; return 0; }
uint32_t SDL_GetQueuedAudioSize(uint32_t d) { aplay(); return aq_n - aq_at; }
void SDL_ClearQueuedAudio(uint32_t d) { aplay(); aq_n = aq_at = 0; going = 0; }
void SDL_LockAudioDevice(uint32_t d) {}
void SDL_UnlockAudioDevice(uint32_t d) {}
void SDL_FreeWAV(void *p) { free(p); fprintf(lg(), "sound let go\n"); }
void SDL_MixAudioFormat(int16_t *d, const int16_t *s, uint16_t f, uint32_t n, int v) { for (uint32_t i = 0; i < n / 2; i++) d[i] += s[i] * v / 128; }
typedef struct { int n; int16_t b[1 << 17]; } AStream;
void *SDL_NewAudioStream(uint16_t f, uint8_t c, int r, uint16_t f2, uint8_t c2, int r2) { return r == 32000 && r2 == 48000 ? calloc(1, sizeof(AStream)) : 0; }
int SDL_AudioStreamPut(AStream *s, const int16_t *p, int n) { for (int i = 0; i < n / 4 * 3 / 2; i++) { s->b[s->n * 2] = p[i * 2 / 3 * 2]; s->b[s->n++ * 2 + 1] = p[i * 2 / 3 * 2 + 1]; } return 0; }
int SDL_AudioStreamGet(AStream *s, void *p, int n) { int k = s->n * 4 < n ? s->n * 4 : n; memcpy(p, s->b, k); memmove(s->b, (char *)s->b + k, s->n * 4 - k); s->n -= k / 4; return k; }
void SDL_FreeAudioStream(void *s) { free(s); }
