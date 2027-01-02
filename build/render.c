/* render IN OUT width height cover top ambilight
   ambilight: 0 bez tla, 1 nieruchome, 2 czesci okladki i kolory dla lava.c */
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include "lava.h"
#include <sys/resource.h>
#ifdef __arm__
#include <sys/auxv.h>
#endif
/* okladka przychodzi z sieci: tylko JPEG i PNG, z limitem wymiarow, pamieci i czasu */
#define STBI_ONLY_JPEG
#define STBI_ONLY_PNG
#define STBI_MAX_DIMENSIONS 4096
#define MAX_PIXELS (9 * 1000 * 1000)
#define MAX_MEMORY (256UL << 20)
#define MAX_SECONDS 12
#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"
#define CELLS 24
static const float BG[3] = {6, 7, 12};
static unsigned char *img; static int W, H, side, ox, oy;
static void area(float x0, float y0, float x1, float y1, float *c) {
    int a = x0 < 0 ? 0 : x0, b = y0 < 0 ? 0 : y0, e = ceilf(x1), f = ceilf(y1), n = 0;
    c[0] = c[1] = c[2] = 0;
    for (int y = b; y < f && y < side; y++)
        for (int x = a; x < e && x < side; x++, n++)
            for (int k = 0; k < 3; k++) c[k] += img[((y + oy) * W + x + ox) * 3 + k];
    for (int k = 0; k < 3; k++) c[k] /= n ? n : 1;
}
static float cl(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
static float smooth(float t) { t = cl(t, 0, 1); return t * t * (3 - 2 * t); }
/* rozmycie Gaussa w jednym kierunku, 4 kanaly */
static void blur(float *src, float *dst, int gw, int gh, int dx, int dy, float sigma) {
    int r = sigma * 3;
    for (int y = 0; y < gh; y++)
        for (int x = 0; x < gw; x++) {
            float s[4] = {0}, sum = 0;
            for (int i = -r; i <= r; i++) {
                float w = expf(-i * i / (2 * sigma * sigma));
                int u = x + i * dx, v = y + i * dy;
                sum += w;
                if (u < 0 || v < 0 || u >= gw || v >= gh) continue;
                for (int k = 0; k < 4; k++) s[k] += src[(v * gw + u) * 4 + k] * w;
            }
            for (int k = 0; k < 4; k++) dst[(y * gw + x) * 4 + k] = s[k] / sum;
        }
}
/* okladka w trzech prostokatach (srodek, lewy i prawy brzeg bez rogow) oraz kolory i rogi dla lava.c */
static int write_parts(const char *out, int S) {
    int R = lava_radius(S), ok = 1; float step = (float)side / S; char path[600];
    unsigned char *pix = malloc((size_t)S * S * 3);
    if (!pix) return 0;
    for (int y = 0; y < S; y++)
        for (int x = 0; x < S; x++) {
            float c[3]; area(x * step, y * step, (x + 1) * step, (y + 1) * step, c);
            for (int k = 0; k < 3; k++) pix[(y * S + x) * 3 + k] = cl(c[k] + .5f, 0, 255);
        }
    stbi_write_png_compression_level = 1; stbi_write_force_png_filter = 0;
    snprintf(path, sizeof path, "%s-mid.png", out);
    ok &= stbi_write_png(path, S - 2 * R, S, 3, pix + R * 3, S * 3);
    snprintf(path, sizeof path, "%s-left.png", out);
    ok &= stbi_write_png(path, R, S - 2 * R, 3, pix + R * S * 3, S * 3);
    snprintf(path, sizeof path, "%s-right.png", out);
    ok &= stbi_write_png(path, R, S - 2 * R, 3, pix + (R * S + S - R) * 3, S * 3);
    /* 8 kolorow z obwodu okladki, zywe licza sie mocniej; kolejnosc jak katy plam: od prawej, zgodnie z ruchem wskazowek */
    static const int cx[BLOBS] = {2, 2, 1, 0, 0, 0, 1, 2}, cy[BLOBS] = {1, 2, 2, 2, 1, 0, 0, 0};
    struct lava_file head; memset(&head, 0, sizeof head); head.radius = R;
    for (int i = 0; i < BLOBS; i++) {
        float sum = 0, *c = head.color[i];
        for (int y = cy[i] * S / 3; y < (cy[i] + 1) * S / 3; y += 2)
            for (int x = cx[i] * S / 3; x < (cx[i] + 1) * S / 3; x += 2) {
                unsigned char *p = pix + (y * S + x) * 3;
                int hi = p[0] > p[1] ? p[0] : p[1], lw = p[0] < p[1] ? p[0] : p[1];
                if (p[2] > hi) hi = p[2];
                if (p[2] < lw) lw = p[2];
                float w = 4 + (hi - lw) * (hi - lw) / 64.f;
                sum += w; for (int k = 0; k < 3; k++) c[k] += p[k] * w;
            }
        float m = 0; for (int k = 0; k < 3; k++) m += (c[k] /= sum) / 3;
        for (int k = 0; k < 3; k++) c[k] = cl(m + (c[k] - m) * 1.3f, 0, 255);
        float lum = .3f * c[0] + .6f * c[1] + .1f * c[2], dim = lum > 130 ? 130 / lum : 1;
        for (int k = 0; k < 3; k++) c[k] *= dim;
    }
    snprintf(path, sizeof path, "%s.colors", out);
    FILE *f = fopen(path, "wb");
    if (!f) return 0;
    ok &= fwrite(&head, sizeof head, 1, f) == 1;
    for (int q = 0; q < 4; q++)
        for (int y = 0; y < R; y++)
            ok &= fwrite(pix + ((q & 2 ? S - R + y : y) * S + (q & 1 ? S - R : 0)) * 3, 3, R, f) == (size_t)R;
    return !fclose(f) && ok;
}
int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "lava")) {
#ifdef __arm__
        if (!(getauxval(AT_HWCAP) & 1 << 12)) return 3;   /* procesor bez NEON */
#endif
        return lava_main(argc, argv);
    }
    if (argc != 8) return 2;
    int CW = atoi(argv[3]), CH = atoi(argv[4]), S = atoi(argv[5]), top = atoi(argv[6]), ambi = atoi(argv[7]), ch;
    if (CW < 16 || CW > 3000 || CH < 16 || CH > 2000 || S < CELLS || S > CW || top < 0 || top + S > CH) return 2;
    struct rlimit mem = {MAX_MEMORY, MAX_MEMORY}, cpu = {MAX_SECONDS, MAX_SECONDS};
    setrlimit(RLIMIT_AS, &mem); setrlimit(RLIMIT_CPU, &cpu);
    if (!stbi_info(argv[1], &W, &H, &ch) || W < 1 || H < 1 || (long long)W * H > MAX_PIXELS) return 1;
    img = stbi_load(argv[1], &W, &H, &ch, 3);
    if (!img) return 1;
    side = W < H ? W : H; ox = (W - side) / 2; oy = (H - side) / 2;
    if (ambi == 2) return !write_parts(argv[2], S);
    int L = (CW - S) / 2;
    float cell = (float)S / CELLS, mean[3] = {0};
    int gw = CW / cell + 3, gh = CH / cell + 3;
    float *a = calloc(gw * gh * 4, sizeof(float)), *b = calloc(gw * gh * 4, sizeof(float));
    if (!a || !b) return 1;
    for (int y = 0; y < gh; y++)
        for (int x = 0; x < gw; x++) {
            float px = (x + 0.5f) * cell - L, py = (y + 0.5f) * cell - top, c[3];
            if (px < 0 || py < 0 || px >= S || py >= S) continue;
            float u = (float)side / CELLS, sx = floorf(px / cell), sy = floorf(py / cell);
            area(sx * u, sy * u, (sx + 1) * u, (sy + 1) * u, c);
            float m = (c[0] + c[1] + c[2]) / 3;
            for (int k = 0; k < 3; k++) {
                a[(y * gw + x) * 4 + k] = cl(m + (c[k] - m) * 1.5f, 0, 255);
                mean[k] += a[(y * gw + x) * 4 + k];
            }
            a[(y * gw + x) * 4 + 3] = 1;
        }
    float n = 0;
    for (int i = 0; i < gw * gh; i++) n += a[i * 4 + 3];
    for (int k = 0; k < 3; k++) mean[k] /= n ? n : 1;
    blur(a, b, gw, gh, 1, 0, 4.5f);
    blur(b, a, gw, gh, 0, 1, 4.5f);
    unsigned char *out = malloc((size_t)CW * CH * 3);
    if (!out) return 1;
    float R = S * 0.03f, step = (float)side / S, fade = S * 0.2f;
    unsigned seed = 1;
    for (int y = 0; y < CH; y++)
        for (int x = 0; x < CW; x++) {
            float px = x + 0.5f - L, py = y + 0.5f - top, p[3] = {BG[0], BG[1], BG[2]};
            float d = hypotf(px - cl(px, R, S - R), py - cl(py, R, S - R)) - R;
            if (ambi && d > -1) {
                float u = cl((x + 0.5f) / cell - 0.5f, 0, gw - 2), v = cl((y + 0.5f) / cell - 0.5f, 0, gh - 2), g[4];
                int i = u, j = v;
                float fx = u - i, fy = v - j;
                for (int k = 0; k < 4; k++)
                    g[k] = (a[(j * gw + i) * 4 + k] * (1 - fx) + a[(j * gw + i + 1) * 4 + k] * fx) * (1 - fy)
                         + (a[((j + 1) * gw + i) * 4 + k] * (1 - fx) + a[((j + 1) * gw + i + 1) * 4 + k] * fx) * fy;
                if (g[3] > 1e-4f) {
                    float col[3], lum = 0;
                    for (int k = 0; k < 3; k++) col[k] = g[k] / g[3] * 0.65f + mean[k] * 0.35f;
                    lum = 0.3f * col[0] + 0.6f * col[1] + 0.1f * col[2];
                    float dim = lum > 130 ? 130 / lum : 1;   /* jasne okladki nie swieca na bialo */
                    float edge = smooth(x / fade) * smooth((CW - 1 - x) / fade) * smooth(y / (top * 0.8f + 1))
                               * smooth((CH - 1 - y) / ((CH - top - S) * 0.8f + 1));
                    float al = cl(g[3] * 1.5f, 0, 1) * 0.75f * edge;
                    seed = seed * 1103515245u + 12345u; float r1 = (seed >> 16 & 255) / 255.0f;
                    seed = seed * 1103515245u + 12345u; float r2 = (seed >> 16 & 255) / 255.0f;
                    for (int k = 0; k < 3; k++) p[k] += (col[k] * dim - p[k]) * al + (al > 0.004f ? r1 - r2 : 0);
                }
            }
            float cover = cl(0.5f - d, 0, 1);
            if (cover > 0 && px > 0 && py > 0 && px < S && py < S) {
                float c[3];
                area((px - 0.5f) * step, (py - 0.5f) * step, (px + 0.5f) * step, (py + 0.5f) * step, c);
                for (int k = 0; k < 3; k++) p[k] += (c[k] - p[k]) * cover;
            }
            for (int k = 0; k < 3; k++) out[(y * CW + x) * 3 + k] = cl(p[k] + 0.5f, 0, 255);
        }
    stbi_write_png_compression_level = 2;
    return !stbi_write_png(argv[2], CW, CH, 3, out, CW * 3);
}
