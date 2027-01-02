/* Ambilight jak lampa lawowa.
   render lava SZEROKOSC WYSOKOSC OKLADKA GORA KATALOG
   Polecenia na wejsciu: "c PLIK" = kolory nowej okladki, "n" = nastepna klatka.
   Odpowiedz na "n": "NUMER OKLADKA MILISEKUNDY", klatka jest w KATALOG/lava-NUMER.png.
   Klatki maja palete 256 kolorow i nie sa pakowane, zeby E2 wczytywalo je jak najszybciej. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include "lava.h"

#define CELL 16
#define FADE 2.0            /* tyle sekund trwa przejscie kolorow */
#define PAL 256
#define LUT 32
static const float BG[3] = {6, 7, 12};
static int W, H, S, T, L, R, gw, gh;
static float *grid;                       /* kolory w wezlach siatki */
static unsigned char *frame, *corner;     /* indeksy palety; rogi okladki RGB */
static float pal[PAL][3], from[BLOBS][3], to[BLOBS][3], now[BLOBS][3];
static float glow, glow_from; static double fade_start;
static struct mix { unsigned char a, b, part, known; } lut[LUT * LUT * LUT];
static float lo[3], span[3];
static int pal_ready;
static float soa[3][PAL] __attribute__((aligned(16)));   /* kopia palety wygodna dla NEON */

static double seconds(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
static float cl(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
static float smooth(float t) { t = cl(t, 0, 1); return t * t * (3 - 2 * t); }

/* ---- PNG bez kompresji */
static unsigned crc_table[8][256];
static void crc_init(void) {
    for (unsigned n = 0; n < 256; n++) {
        unsigned c = n;
        for (int k = 0; k < 8; k++) c = c & 1 ? 0xedb88320u ^ c >> 1 : c >> 1;
        crc_table[0][n] = c;
    }
    for (unsigned n = 0; n < 256; n++)
        for (int k = 1; k < 8; k++) crc_table[k][n] = crc_table[k - 1][n] >> 8 ^ crc_table[0][crc_table[k - 1][n] & 255];
}
static unsigned crc(unsigned c, const unsigned char *p, size_t n) {
    for (; n >= 8; n -= 8, p += 8) {
        c ^= p[0] | p[1] << 8 | p[2] << 16 | (unsigned)p[3] << 24;
        c = crc_table[7][c & 255] ^ crc_table[6][c >> 8 & 255] ^ crc_table[5][c >> 16 & 255] ^ crc_table[4][c >> 24]
          ^ crc_table[3][p[4]] ^ crc_table[2][p[5]] ^ crc_table[1][p[6]] ^ crc_table[0][p[7]];
    }
    while (n--) c = crc_table[0][(c ^ *p++) & 255] ^ c >> 8;
    return c;
}
static void be(unsigned char *p, unsigned v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }
static int chunk(FILE *f, const char *type, const unsigned char *data, size_t n) {
    unsigned char h[8], e[4];
    be(h, n); memcpy(h + 4, type, 4);
    be(e, ~crc(crc(~0u, h + 4, 4), data, n));
    return fwrite(h, 1, 8, f) == 8 && (!n || fwrite(data, 1, n, f) == n) && fwrite(e, 1, 4, f) == 4;
}
static int write_png(const char *path) {
    static unsigned char *out;
    size_t raw = (size_t)(W + 1) * H, blocks = (raw + 65534) / 65535;   /* wiersz = filtr 0 + indeksy */
    if (!out && !(out = malloc(raw + blocks * 5 + 6))) return 0;
    unsigned char *o = out; *o++ = 0x78; *o++ = 1;
    unsigned a = 1, b = 0;
    for (size_t at = 0; at < raw; at += 65535) {
        size_t n = raw - at < 65535 ? raw - at : 65535;
        *o++ = at + n == raw; *o++ = n; *o++ = n >> 8; *o++ = ~n; *o++ = ~n >> 8;
        memcpy(o, frame + at, n); o += n;
    }
    for (size_t at = 0; at < raw; at += 5552) {
        size_t n = raw - at < 5552 ? raw - at : 5552;
        for (size_t i = 0; i < n; i++) { a += frame[at + i]; b += a; }
        a %= 65521; b %= 65521;
    }
    be(o, b << 16 | a); o += 4;
    unsigned char head[13], colors[PAL * 3];
    be(head, W); be(head + 4, H); memcpy(head + 8, "\10\3\0\0\0", 5);
    for (int i = 0; i < PAL; i++) for (int k = 0; k < 3; k++) colors[i * 3 + k] = cl(pal[i][k] + .5f, 0, 255);
    FILE *f = fopen(path, "wb");
    if (!f) return 0;
    int ok = fwrite("\x89PNG\r\n\x1a\n", 1, 8, f) == 8 && chunk(f, "IHDR", head, 13) && chunk(f, "PLTE", colors, sizeof colors)
          && chunk(f, "IDAT", out, o - out) && chunk(f, "IEND", NULL, 0);
    return !fclose(f) && ok;
}

/* ---- ruch: plamy kraza wokol okladki, unosza sie i opadaja, rosna i maleja */
static void field(double t) {
    float bx[BLOBS], by[BLOBS], inv[BLOBS];
    float cx = L + S / 2.f, cy = T + S / 2.f, side = L, room = (H - S) / 2.f;
    for (int i = 0; i < BLOBS; i++) {
        /* polowa plam krazy w jedna strone, polowa w druga, wiec sie mijaja i zlewaja */
        double a = 2 * M_PI * i / BLOBS + t * (i & 1 ? .05 : -.04) + .5 * sin(t * .07 + i * 2.1);
        float rx = S * .5f + side * (.34f + .22f * sinf(t * .10f + i * 1.7f)), ry = S * .5f + room * (.25f + .45f * sinf(t * .13f + i * 2.9f));
        bx[i] = cx + rx * cosf(a);
        by[i] = cy + ry * sinf(a) + S * .12f * sinf(t * .17f + i * 1.3f);
        float r = S * (.36f + .08f * sinf(t * .15f + i * 2.3f));
        inv[i] = 1 / (2 * r * r);
    }
    float fadew = side * .55f, top = T * .95f + 1, low = (H - T - S) * .95f + 1;
    for (int y = 0; y < gh; y++)
        for (int x = 0; x < gw; x++) {
            float px = x * CELL, py = y * CELL, *g = grid + (y * gw + x) * 3, sum = 1e-6f, col[3] = {0}, body = 0;
            for (int i = 0; i < BLOBS; i++) {
                float dx = px - bx[i], dy = py - by[i], w = expf(-(dx * dx + dy * dy) * inv[i]);
                body += w; w *= w;   /* plamy maja troche wyrazniejsze granice kolorow */
                sum += w;
                for (int k = 0; k < 3; k++) col[k] += now[i][k] * w;
            }
            float d = hypotf(px - cl(px, L, L + S), py - cl(py, T, T + S)) / S;
            float light = .25f * expf(-d * 4) + .75f * (1 - expf(-body * body * .5f)) * expf(-d * .9f);
            float edge = smooth(px / fadew) * smooth((W - 1 - px) / fadew) * smooth(py / top) * smooth((H - 1 - py) / low);
            float al = cl(light, 0, 1) * .72f * edge * glow;
            for (int k = 0; k < 3; k++) g[k] = BG[k] + (col[k] / sum - BG[k]) * al;
        }
}

/* ---- paleta: k-srednich, kazda klatka poprawia palete poprzedniej, wiec kolory nie skacza */
static void sync_palette(void) { for (int i = 0; i < PAL; i++) for (int k = 0; k < 3; k++) soa[k][i] = pal[i][k]; }
static int nearest(const float *c) {
    float d[PAL] __attribute__((aligned(16))), low = 1e18f, x = c[0], y = c[1], z = c[2];
    for (int i = 0; i < PAL; i++) {
        float a = x - soa[0][i], b = y - soa[1][i], e = z - soa[2][i];
        d[i] = a * a + b * b + e * e;
    }
    for (int i = 0; i < PAL; i++) low = d[i] < low ? d[i] : low;
    int i = 0;
    while (i < PAL - 1 && d[i] > low) i++;
    return i;
}
static int samples(float (*out)[3], int max) {
    static int step; int n = 0; step++;
    for (int y = 0; y < gh && n < max; y++)
        for (int x = (y + step) & 1; x < gw && n < max; x += 2) {   /* szachownica, co klatke druga polowa */
            int px = x * CELL, py = y * CELL;
            if (px > L + CELL && px < L + S - CELL && py > T + CELL && py < T + S - CELL) continue;
            memcpy(out[n++], grid + (y * gw + x) * 3, 12);
        }
    for (int i = 0; i < 4 * R * R && n < max; i += 7) {   /* rogi okladki tez musza miec swoje kolory */
        for (int k = 0; k < 3; k++) out[n][k] = corner[i * 3 + k];
        n++;
    }
    return n;
}
static void palette(void) {
    static float pts[8192][3], err[8192];
    int n = samples(pts, 8192), rounds = pal_ready ? 1 : 12;
    if (!pal_ready) for (int i = 0; i < PAL; i++) memcpy(pal[i], pts[(long)i * n / PAL], 12);
    while (rounds--) {
        sync_palette();
        static float sum[PAL][3]; static int cnt[PAL];
        memset(sum, 0, sizeof sum); memset(cnt, 0, sizeof cnt);
        for (int i = 0; i < n; i++) {
            int p = nearest(pts[i]); float e = 0;
            for (int k = 0; k < 3; k++) { sum[p][k] += pts[i][k]; e += (pts[i][k] - pal[p][k]) * (pts[i][k] - pal[p][k]); }
            cnt[p]++; err[i] = e;
        }
        /* kolory uzywane przez garstke punktow ida tam, gdzie blad jest najwiekszy */
        int moves = pal_ready ? 6 : 24;
        for (int i = 0; i < PAL; i++) {
            if (cnt[i]) for (int k = 0; k < 3; k++) pal[i][k] += (sum[i][k] / cnt[i] - pal[i][k]) * (pal_ready ? .6f : 1);
            else if (moves-- > 0) {
                int w = 0;
                for (int j = 1; j < n; j++) if (err[j] > err[w]) w = j;
                if (err[w] < 6) continue;
                memcpy(pal[i], pts[w], 12);
                for (int j = 0; j < n; j++) {   /* sasiedzi tego punktu juz sa obsluzeni */
                    float e = 0;
                    for (int k = 0; k < 3; k++) e += (pts[j][k] - pts[w][k]) * (pts[j][k] - pts[w][k]);
                    if (e < err[j]) err[j] = e;
                }
            }
        }
    }
    pal_ready = 1; sync_palette();
    for (int k = 0; k < 3; k++) {   /* zakres tablicy obejmuje wszystkie wezly i zapas na szum */
        float a = 255, b = 0;
        for (int i = 0; i < gw * gh; i++) { float v = grid[i * 3 + k]; if (v < a) a = v; if (v > b) b = v; }
        span[k] = (LUT - 2) / (b - a + 1); lo[k] = a - 1 / span[k];
    }
    memset(lut, 0, sizeof lut);
}
/* kolor = mieszanka dwoch kolorow palety w takiej proporcji, zeby z daleka wyszedl wlasciwy */
static void mix(int index) {
    struct mix *e = &lut[index];
    int q[3] = {index >> 10, index >> 5 & 31, index & 31};
    float m[3], far[3], dot = 0, len = 0;
    for (int k = 0; k < 3; k++) m[k] = lo[k] + (q[k] + .5f) / span[k];
    e->a = nearest(m);
    for (int k = 0; k < 3; k++) far[k] = 2 * m[k] - pal[e->a][k];
    e->b = nearest(far);
    for (int k = 0; k < 3; k++) { float d = pal[e->b][k] - pal[e->a][k]; dot += (m[k] - pal[e->a][k]) * d; len += d * d; }
    e->part = len > 0 ? cl(dot / len, 0, 1) * 64 + .5f : 0;
    e->known = 1;
}

/* Trzy kanaly po 21 bitow (5 bitow indeksu, 16 ulamka) w jednej liczbie: jedno dodawanie na piksel. */
#define PACK(a, b, c) ((int64_t)(a) * (1LL << 42) + (int64_t)(b) * (1 << 21) + (c))
static void paint(void) {
    static unsigned char order[8][8]; static int64_t noise[8][8]; static int ready;
    if (!ready) {   /* macierz Bayera */
        for (int y = 0; y < 8; y++) for (int x = 0; x < 8; x++) {
            int v = 0;
            for (int b = 0; b < 3; b++) { int p = x >> b & 1, q = y >> b & 1; v = v << 2 | (p ^ q) << 1 | q; }
            int f = v * 1024 + 512 - 32768;
            order[y][x] = v; noise[(y + 2) & 7][(x + 5) & 7] = PACK(f, f, f);   /* szum zaciera stopnie tablicy */
        }
        ready = 1;
    }
    for (int y = 0; y < H; y++) {
        unsigned char *o = frame + (size_t)y * (W + 1); *o++ = 0;
        const unsigned char *ord = order[y & 7]; const int64_t *dust = noise[y & 7];
        int gy = y / CELL, inside = y >= T && y < T + S; float fy = (y % CELL) / (float)CELL;
        const float *a = grid + gy * gw * 3, *b = a + gw * 3;
        int32_t node[3][256];
        for (int k = 0; k < 3; k++)
            for (int i = 0; i < gw; i++)
                node[k][i] = (a[i * 3 + k] + (b[i * 3 + k] - a[i * 3 + k]) * fy - lo[k]) * span[k] * 65536;
        for (int x = 0; x < W; ) {
            if (inside && x == L) { memset(o + x, 0, S); x += S; continue; }   /* zasloni to okladka */
            int gx = x / CELL, end = (gx + 1) * CELL; if (end > W) end = W;
            if (inside && x < L && end > L) end = L;
            int s[3], c[3];
            for (int k = 0; k < 3; k++) { s[k] = (node[k][gx + 1] - node[k][gx]) / CELL; c[k] = node[k][gx] + s[k] * (x - gx * CELL); }
            int64_t v = PACK(c[0], c[1], c[2]), step = PACK(s[0], s[1], s[2]);
            for (; x < end; x++, v += step) {
                uint64_t w = v + dust[x & 7];
                int index = (w >> 48 & 0x7c00) | (w >> 32 & 0x3e0) | (w >> 16 & 31);
                if (!lut[index].known) mix(index);
                struct mix m = lut[index];
                o[x] = m.a ^ ((m.a ^ m.b) & -(ord[x & 7] < m.part));   /* bez skoku, bo procesor by go nie zgadl */
            }
        }
    }
    /* zaokraglone rogi okladki na zywym tle */
    for (int q = 0; q < 4; q++)
        for (int y = 0; y < R; y++)
            for (int x = 0; x < R; x++) {
                int px = L + (q & 1 ? S - R + x : x), py = T + (q & 2 ? S - R + y : y);
                float dx = q & 1 ? x + .5f : R - x - .5f, dy = q & 2 ? y + .5f : R - y - .5f;
                float cover = cl(R + .5f - hypotf(dx, dy), 0, 1), v[3];
                const unsigned char *src = corner + ((q * R + y) * R + x) * 3;
                const float *g = grid + (py / CELL * gw + px / CELL) * 3, *h = g + gw * 3;
                float fx = (px % CELL) / (float)CELL, fy = (py % CELL) / (float)CELL;
                for (int k = 0; k < 3; k++) {
                    float u = (g[k] + (g[k + 3] - g[k]) * fx) * (1 - fy) + (h[k] + (h[k + 3] - h[k]) * fx) * fy;
                    v[k] = u + (src[k] - u) * cover;
                }
                frame[(size_t)py * (W + 1) + 1 + px] = nearest(v);
            }
}

static int load_colors(const char *path) {
    struct lava_file head; unsigned char *tiles = malloc(4 * R * R * 3);
    FILE *f = fopen(path, "rb");
    int ok = tiles && f && fread(&head, sizeof head, 1, f) == 1 && head.radius == R && fread(tiles, 1, 4 * R * R * 3, f) == (size_t)(4 * R * R * 3);
    if (f) fclose(f);
    if (ok) {
        memcpy(corner, tiles, 4 * R * R * 3);
        memcpy(from, now, sizeof from);
        for (int i = 0; i < BLOBS; i++) for (int k = 0; k < 3; k++) to[i][k] = cl(head.color[i][k], 0, 255);
        glow_from = glow;
        if (glow <= 0) memcpy(from, to, sizeof from);   /* pierwsza okladka: samo rozjasnianie */
        fade_start = seconds();
    }
    free(tiles);
    return ok;
}

int lava_main(int argc, char **argv) {
    if (argc != 7) return 2;
    W = atoi(argv[2]); H = atoi(argv[3]); S = atoi(argv[4]); T = atoi(argv[5]);
    if (W < 64 || W > 3000 || H < 64 || H > 2000 || S < 40 || S > W - 2 || T < 0 || T + S > H) return 2;
    struct rlimit mem = {192UL << 20, 192UL << 20}; setrlimit(RLIMIT_AS, &mem);
    L = (W - S) / 2; R = lava_radius(S); gw = W / CELL + 2; gh = H / CELL + 2;
    grid = calloc(gw * gh * 3, sizeof(float)); frame = calloc(H, W + 1); corner = calloc(4 * R * R, 3);
    if (!grid || !frame || !corner) return 1;
    crc_init();
    double start = seconds() - 100; int number = 0, cover = 0; char line[512], path[600];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\n")] = 0;
        if (line[0] == 'c' && line[1] == ' ') { if (!load_colors(line + 2)) return 1; cover++; continue; }
        if (line[0] != 'n') continue;
        double t = seconds(); float p = smooth((t - fade_start) / FADE);
        for (int i = 0; i < BLOBS; i++) for (int k = 0; k < 3; k++) now[i][k] = from[i][k] + (to[i][k] - from[i][k]) * p;
        glow = cover ? glow_from + (1 - glow_from) * p : 0;
        field(t - start); palette(); paint();
        snprintf(path, sizeof path, "%s/lava-%d.png", argv[6], ++number);
        if (!write_png(path)) return 1;
        printf("%d %d %d\n", number, cover, (int)((seconds() - t) * 1000 + .5)); fflush(stdout);
    }
    return 0;
}
