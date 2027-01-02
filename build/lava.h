#define BLOBS 8
/* plik z kolorami okladki: naglowek, potem 4 rogi po radius*radius pikseli RGB */
struct lava_file { int radius; float color[BLOBS][3]; };
static inline int lava_radius(int side) { int r = side * 3 / 100; return r < 1 ? 1 : r; }
int lava_main(int argc, char **argv);
