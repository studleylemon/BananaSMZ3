/* SMZ3-DS's menu music: an original piece, notes and sounds alike, all made here.
   cc -O2 -o song tools/bake_song.c -lm && ./song smz3/data/menu.wav [plain.wav]
   40 bars of 96 beats a minute in D minor, 100 seconds, and round again without a seam.
   Pulse waves, a triangle of 16 steps, FM bells, noise drums and an echo, as the consoles of 8 and 16 bits had them. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define RATE 32000
#define STEP 5000                       /* a sixteenth */
#define BARS 40
#define LEN (BARS * 16 * STEP)
#define TAU 6.283185307179586
static float dry[2][LEN], wet[2][LEN], pads[2][LEN], out[2][LEN], duck[LEN];
static unsigned seed = 7;
static double noise(void) { seed = seed * 1664525u + 1013904223u; return (int32_t)seed / 2147483648.0; }
static double hz(double n) { return 440 * pow(2, (n - 69) / 12); }
/* the off sixteenths come a little late: it swings */
static int at(int bar, double step) { int s = (int)step; return (int)((bar * 16 + step) * STEP) + (s % 2 ? 420 : 0); }

static void put(float b[2][LEN], int i, double v, double pan) {
    i %= LEN;                           /* what rings on past the end is heard at the start */
    b[0][i] += v * sqrt(.5 - pan / 2); b[1][i] += v * sqrt(.5 + pan / 2);
}
static double blep(double t, double d) {
    if (t < d) { t /= d; return t + t - t * t - 1; }
    if (t > 1 - d) { t = (t - 1) / d; return t * t + t + t + 1; }
    return 0;
}
static double pulse(double p, double d, double w) {
    double q = p + 1 - w; q -= floor(q);
    return (p < w ? 1 : -1) + blep(p, d) - blep(q, d) - (2 * w - 1);
}
static double env(double t, double len, double a, double d, double s, double r) {
    double v = t < a ? t / a : s + (1 - s) * exp(-(t - a) / d);
    return t > len ? v * fmax(0, 1 - (t - len) / r) : v;
}
enum { LEAD, HORN, PLUCK, ARP };
static void tone(int kind, double note, int from, double steps, double vol, double pan, double echo, double slide) {
    double vol0, len = steps * STEP / (double)RATE, rel = kind == PLUCK ? .12 : .07, p = 0, p2 = .3, lp = 0;
    int n = (int)((len + rel) * RATE);
    for (int i = 0; i < n; i++) {
        double t = i / (double)RATE, f = hz(note), v, e;
        if (slide) f *= pow(2, slide / 12 * exp(-t / .022));
        if (kind <= HORN && t > .16) f *= 1 + .0055 * fmin(1, (t - .16) / .25) * sin(TAU * 5.4 * t);
        double d = f / RATE; p += d; p -= floor(p); p2 += d * 1.0045; p2 -= floor(p2);
        if (kind == LEAD) { v = .62 * pulse(p, d, .25 + .06 * sin(TAU * .7 * t)) + .38 * pulse(p2, d, .5); e = env(t, len, .004, .22, .62, rel); }
        else if (kind == HORN) { v = .5 * pulse(p, d, .5) + .5 * pulse(p2, d, .34); e = env(t, len, .022, .35, .72, rel); }
        else if (kind == PLUCK) { v = pulse(p, d, .125 + .1 * exp(-t / .05)); e = env(t, len, .002, .13, .06, rel); }
        else { v = pulse(p, d, .125 + .1 * (.5 + .5 * sin(TAU * from / (double)LEN * 6))); e = env(t, len, .002, .07, .12, rel); }
        double cut = kind == HORN ? .3 + .35 * exp(-t / .2) : kind == LEAD ? .7 : .75; vol0 = vol * 1.35;
        lp += (v - lp) * cut; v = lp * e * vol0;
        put(dry, from + i, v, pan); put(wet, from + i, v * echo, -pan);
    }
}
static void bell(double note, int from, double vol, double pan, double echo) {
    for (int i = 0; i < RATE * 2; i++) {
        double t = i / (double)RATE, w = TAU * hz(note) * t;
        double v = sin(w + 2.4 * exp(-t / .22) * sin(w * 3.5)) * exp(-t / .5) * vol * fmin(1, i / 40.0) * fmin(1, (2 - t) * 4);
        put(dry, from + i, v, pan); put(wet, from + i, v * echo, -pan);
    }
}
/* the triangle of an 8 bit console, in its 16 steps, with a sine below it */
static void bass(double note, int from, double steps, double vol, double slide) {
    double len = steps * STEP / (double)RATE, p = .25, lp = 0; int n = (int)((len + .03) * RATE);
    for (int i = 0; i < n; i++) {
        double t = i / (double)RATE, f = hz(note + slide * exp(-t / .03));
        p += f / RATE; p -= floor(p);
        double tri = floor((p < .5 ? 4 * p - 1 : 3 - 4 * p) * 7.5 + .5) / 7.5;
        lp += (tri - lp) * .3;
        put(dry, from + i, (.62 * lp + .2 * sin(TAU * (p - .25)) + .2 * pulse(p, f / RATE, .3)) * env(t, len, .004, .5, .75, .03) * vol * .72, 0);
    }
}
static void pad(const int *notes, int bar, double bars, double vol, double bright) {
    double len = bars * 16 * STEP / RATE; int n = (int)((len + .5) * RATE);
    for (int k = 0; k < 4; k++) for (int v = 0; v < 2; v++) {
        double p = k * .23 + v * .41, lp = 0, lp2 = 0, f = hz(notes[k]) * (v ? 1.004 : .996), d = f / RATE;
        for (int i = 0; i < n; i++) {
            double t = i / (double)RATE; p += d; p -= floor(p);
            double cut = bright * (.75 + .25 * sin(TAU * t / 5 + k));
            lp += (pulse(p, d, .5 + .3 * sin(TAU * (.21 + .05 * k) * t + v * 2)) - lp) * cut; lp2 += (lp - lp2) * cut;
            put(pads, at(bar, 0) + i, lp2 * vol * fmin(1, t / .25) * (t > len ? 1 - (t - len) / .5 : 1), v ? .9 : -.9);
        }
    }
}
static void kick(int from, double vol) {
    double p = 0;
    for (int i = 0; i < RATE * .32; i++) {
        double t = i / (double)RATE; p += (46 + 130 * exp(-t / .024)) / RATE;
        put(dry, from + i, (sin(TAU * p) * exp(-t / .12) + .25 * noise() * exp(-t / .003)) * vol * .72 * fmin(1, (.32 - t) * 40), 0);
    }
    for (int i = 0; i < RATE * .3; i++) { float *d = &duck[(from + i) % LEN]; *d = fmin(*d, 1 - .5 * exp(-i / (RATE * .09))); }
}
static void hit(int from, double vol, double tail, double body, double tone_hz, double pan, int hold, double echo) {
    double n = 0, last = 0, hp = 0;     /* the noise is held for some samples, as the old chips' was */
    for (int i = 0; i < RATE * tail * 5; i++) {
        double t = i / (double)RATE;
        if (i % hold == 0) n = noise();
        hp = .72 * (hp + n - last); last = n;
        double v = (hp * exp(-t / tail) + body * sin(TAU * tone_hz * t * (1 + .5 * exp(-t / .01))) * exp(-t / .055)) * vol;
        put(dry, from + i, v, pan); put(wet, from + i, v * echo, -pan);
    }
}
typedef struct { int n, len; } Note;    /* n: 0 rests */
static void line(int kind, const Note *m, int bar, double vol, double pan, double echo, int up) {
    for (int s = 0, last = 0; m->len; s += m->len, m++) {
        if (m->n) tone(kind, m->n + up, at(bar + s / 16, s % 16), m->len * .93, vol, pan, echo, last && m->len >= 4 ? (last < m->n ? -1.5 : 1) : 0);
        last = m->n;
    }
}
/* what each bar stands on: the bass, and four notes above */
typedef struct { int root, up[4]; } Chord;
static const Chord VERSE[8] = {{38, {57, 60, 64, 65}}, {34, {57, 58, 62, 65}}, {31, {58, 62, 65, 69}}, {33, {57, 61, 64, 67}},
    {38, {57, 60, 64, 65}}, {34, {57, 58, 62, 65}}, {36, {58, 62, 64, 67}}, {33, {58, 61, 64, 67}}};
static const Chord HERO[8] = {{34, {58, 62, 65, 69}}, {36, {55, 60, 64, 67}}, {38, {57, 62, 65, 69}}, {33, {57, 60, 65, 69}},
    {34, {58, 62, 65, 69}}, {36, {58, 60, 64, 67}}, {38, {57, 62, 66, 69}}, {33, {57, 61, 64, 67}}};
static const Chord DEEP[8] = {{26, {57, 62, 64, 65}}, {27, {58, 62, 65, 67}}, {26, {57, 62, 64, 65}}, {27, {58, 62, 63, 67}},
    {26, {57, 60, 62, 65}}, {32, {56, 60, 63, 67}}, {31, {58, 62, 65, 69}}, {33, {58, 61, 64, 67}}};
static const Note SONG[] = {{69,3},{74,3},{76,2},{77,4},{76,2},{74,2},  {74,3},{72,3},{69,6},{0,4},
    {70,3},{74,3},{77,2},{81,4},{79,2},{77,2},  {76,6},{74,2},{73,6},{0,2},
    {69,3},{74,3},{76,2},{77,4},{79,2},{81,2},  {86,6},{84,2},{81,6},{77,2},
    {79,3},{76,3},{72,2},{74,4},{76,4},  {73,6},{76,2},{81,6},{0,2}, {0,0}};
static const Note BRAVE[] = {{77,4},{74,2},{77,2},{82,8},  {79,4},{76,2},{79,2},{84,8},  {81,4},{77,2},{81,2},{86,6},{84,2},
    {84,6},{81,2},{77,8},  {86,4},{84,4},{82,4},{77,4},  {84,4},{82,4},{79,4},{76,4},  {81,8},{78,8},  {76,6},{79,2},{81,8}, {0,0}};
static const Note UNDER[] = {{65,8},{69,8}, {65,8},{62,8}, {67,8},{70,8}, {69,8},{67,8}, {65,8},{69,8}, {74,8},{70,8}, {67,8},{70,8},
    {67,8},{73,8}, {0,0}};

static void drums(int bar, int k, double vol, int fill) {
    static const char *KICK[2] = {"x..x......x.....", "x..x...x..x...x."};
    for (int s = 0; s < 16; s++) {
        if (KICK[k % 2][s] == 'x') kick(at(bar, s), .85 * vol);
        if (s == 4 || s == 12) hit(at(bar, s), .42 * vol, .075, .9, 185, .05, 2, .18);
        if (fill && s >= 12 && s != 12) hit(at(bar, s), .2 * vol + .05 * (s - 12), .05, 1.1, 230 - 25 * (s - 12), -.4 + .25 * (s - 12), 3, .3);
        if (s == 7 && k % 2) hit(at(bar, s), .1 * vol, .04, .6, 200, 0, 2, .1);
        hit(at(bar, s), (s % 4 == 2 ? .24 : s % 2 ? .09 : .15) * vol, s % 8 == 6 ? .06 : .016, 0, 0, s % 2 ? .35 : -.25, 1, .05);
    }
}
static void arps(const Chord *c, int bar, double vol, int wide) {
    static const int WAY[16] = {0, 2, 1, 3, 4, 2, 3, 1, 0, 2, 1, 3, 4, 6, 5, 3};
    for (int s = 0; s < 16; s++) {
        int w = WAY[s];
        tone(ARP, c->up[w % 4] + 12 * (1 + w / 4), at(bar, s), .8, vol * (s % 4 ? .75 : 1), wide * .8 * (s % 2 ? 1 : -1), .55, 0);
    }
}
static void walk(const Chord *c, int bar, double vol) {
    static const struct { int s, len, up; } W[] = {{0, 3, 0}, {3, 2, 0}, {6, 2, 12}, {8, 1, 0}, {10, 3, 0}, {13, 1, 7}, {14, 2, 12}};
    for (int i = 0; i < 7; i++) bass(c->root + W[i].up, at(bar, W[i].s), W[i].len * .9, vol, i == 2 ? -3 : 0);
}

static void save(const char *path, const int16_t *pcm, int n) {         /* 16 bits, as it is */
    FILE *f = fopen(path, "wb"); uint32_t size = n * 4, v; uint16_t h;
#define W4(x) (v = (x), fwrite(&v, 4, 1, f))
#define W2(x) (h = (x), fwrite(&h, 2, 1, f))
    fwrite("RIFF", 4, 1, f); W4(36 + size); fwrite("WAVEfmt ", 8, 1, f); W4(16); W2(1); W2(2); W4(RATE); W4(RATE * 4); W2(4); W2(16);
    fwrite("data", 4, 1, f); W4(size); fwrite(pcm, 4, n, f); fclose(f);
}
static const int TABLE[89] = {7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,
    209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,
    3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767};
static const int MOVE[8] = {-1, -1, -1, -1, 2, 4, 6, 8};
static int nibble(int want, int *was, int *k) {
    int step = TABLE[*k], d = want - *was, c = 0, add = step >> 3;
    if (d < 0) { c = 8; d = -d; }
    if (d >= step) { c |= 4; d -= step; add += step; }
    if (d >= step >> 1) { c |= 2; d -= step >> 1; add += step >> 1; }
    if (d >= step >> 2) { c |= 1; add += step >> 2; }
    *was += c & 8 ? -add : add; *was = *was > 32767 ? 32767 : *was < -32768 ? -32768 : *was;
    *k += MOVE[c & 7]; *k = *k < 0 ? 0 : *k > 88 ? 88 : *k;
    return c;
}
#define BLOCK 1024                      /* bytes, for both sides: 1 + (1024 / 2 - 4) * 2 = 1017 samples */
#define EACH 1017
static void pack(const char *path, const int16_t *pcm, int n) {         /* IMA ADPCM, 4 bits a sample: SDL reads it by itself */
    FILE *f = fopen(path, "wb"); int blocks = (n + EACH - 1) / EACH, k[2] = {0, 0}; uint32_t v; uint16_t h;
    fwrite("RIFF", 4, 1, f); W4(4 + 28 + 12 + 8 + blocks * BLOCK); fwrite("WAVEfmt ", 8, 1, f); W4(20); W2(0x11); W2(2); W4(RATE);
    W4((uint32_t)((double)RATE * BLOCK / EACH)); W2(BLOCK); W2(4); W2(2); W2(EACH);
    fwrite("fact", 4, 1, f); W4(4); W4(n); fwrite("data", 4, 1, f); W4(blocks * BLOCK);
    for (int b = 0; b < blocks; b++) {
        int was[2];
#define S(c, i) (pcm[((b * EACH + (i)) % n) * 2 + (c)])
        for (int c = 0; c < 2; c++) { was[c] = S(c, 0); W2((uint16_t)was[c]); fputc(k[c], f); fputc(0, f); }
        for (int i = 1; i < EACH; i += 8) for (int c = 0; c < 2; c++) for (int j = 0; j < 8; j += 2) {
            int lo = nibble(S(c, i + j), &was[c], &k[c]); fputc(lo | nibble(S(c, i + j + 1), &was[c], &k[c]) << 4, f);
        }
    }
    fclose(f);
}

int main(int argc, char **argv) {
    for (int i = 0; i < LEN; i++) duck[i] = 1;
    for (int bar = 0; bar < BARS; bar++) {
        int part = bar / 8, b = bar % 8; const Chord *c = (part == 2 ? HERO : part == 3 ? DEEP : VERSE) + b;
        pad(c->up, bar, 1, part == 3 ? .05 : .04, part == 0 ? .08 + .02 * b : part == 3 ? .1 : .22);
        if (part == 0) {                                /* stars: it builds */
            arps(c, bar, .05 + .008 * b, 1);
            if (b < 4) bass(c->root, at(bar, 0), 15, .26, 0); else walk(c, bar, .3);
            if (b >= 4) drums(bar, b, b < 6 ? .55 : .8, b == 7);
            if (b % 2 == 0) { bell(c->up[3] + 12, at(bar, 4), .1, .4, .8); bell(c->up[1] + 12, at(bar, 7), .08, -.4, .8); bell(c->up[2] + 12, at(bar, 10), .09, .2, .8); }
        } else if (part == 1 || part == 4) {
            walk(c, bar, .36); drums(bar, b, 1, b == 7 || b == 3 && part == 4);
            arps(c, bar, part == 4 ? .075 : .05, 1);
        } else if (part == 2) {                         /* fields: plucked chords, and a march in the snare */
            walk(c, bar, .34); drums(bar, b, .95, b == 7);
            for (int s = 0; s < 16; s += 2) tone(PLUCK, c->up[(s / 2 * 3) % 4] + 12 + (s % 8 == 6 ? 12 : 0), at(bar, s), 1.8, .11, s % 4 ? .5 : -.5, .5, 0);
            for (int s = 9; s < 12; s++) hit(at(bar, s), .07, .03, .5, 190, .2, 2, .1);
        } else {                                        /* caverns: half as fast, and bells in the dark */
            bass(c->root + 12, at(bar, 0), 7, .34, 0); bass(c->root + 12, at(bar, 10), 2, .28, 0); bass(c->root + 19, at(bar, 13), 2.5, .24, -2);
            kick(at(bar, 0), .8); if (b % 2) kick(at(bar, 10), .7);
            hit(at(bar, 8), .4, .1, .9, 170, 0, 3, .5);
            for (int s = 2; s < 16; s += 4) hit(at(bar, s), .07, .02, 0, 0, s % 8 == 2 ? .5 : -.5, 1, .3);
            static const int DROP[8][3] = {{81, 77, 76}, {82, 79, 74}, {81, 77, 74}, {79, 75, 74}, {84, 81, 77}, {80, 79, 75}, {77, 74, 70}, {76, 73, 70}};
            for (int i = 0; i < 3; i++) bell(DROP[b][i], at(bar, i * 3 + (b % 2 ? 2 : 0)), .15, .5 - .5 * i, .9);
            if (b >= 4) arps(c, bar, .022 * (b - 3), 1);
            if (b == 7) for (int s = 8; s < 16; s++) hit(at(bar, s), .05 + .035 * (s - 8), .04, .8, 180 + 8 * s, .1, 2, .15);
        }
        if (b == 0 && part) hit(at(bar, 0), .2, .45, 0, 0, .3, 1, .3);          /* a cymbal where a part begins */
    }
    line(LEAD, SONG, 8, .2, -.08, .42, 0);
    line(HORN, BRAVE, 16, .27, .05, .4, 0);
    line(LEAD, SONG, 32, .2, -.08, .42, 0);
    line(HORN, UNDER, 32, .15, .35, .3, 0);
    /* the echo: three sixteenths, from side to side, duller each time; twice round, so that the end's is heard at the start */
    static float ring[2][3 * STEP]; double lp[2] = {0, 0}, peak = 0, sum = 0, lo[2] = {0, 0};
    for (int i = 0; i < 2 * LEN; i++) {
        int j = i % LEN, r = i % (3 * STEP); double e[2] = {ring[0][r], ring[1][r]};
        for (int c = 0; c < 2; c++) {
            lp[c] += (wet[c][j] + .46 * e[1 - c] - lp[c]) * .42; ring[c][r] = lp[c];
            double v = (dry[c][j] + .75 * e[c]) * (.8 + .2 * duck[j]) + pads[c][j] * duck[j] * 1.5;
            lo[c] += (v - lo[c]) * .004; v -= lo[c];    /* nothing below what is heard */
            out[c][j] = tanh(v * 1.25);
        }
    }
    for (int c = 0; c < 2; c++) for (int i = 0; i < LEN; i++) { peak = fmax(peak, fabs(out[c][i])); sum += out[c][i] * out[c][i]; }
    static int16_t pcm[LEN * 2];
    for (int i = 0; i < LEN; i++) for (int c = 0; c < 2; c++) pcm[i * 2 + c] = (int16_t)lrint(out[c][i] / peak * 29000);
    printf("%d samples, peak %.2f, loudness %.1f dB\n", LEN, peak, 10 * log10(sum / LEN / 2 / peak / peak));
    for (int part = 0; part < 5; part++) { double s = 0; for (int i = part * LEN / 5; i < (part + 1) * LEN / 5; i++) s += out[0][i] * out[0][i]; printf("  part %d: %.1f dB\n", part, 10 * log10(s * 5 / LEN / peak / peak)); }
    if (argc > 1) pack(argv[1], pcm, LEN);
    if (argc > 2) save(argv[2], pcm, LEN);
    return 0;
}
