/* Ochrona stosu z losowa wartoscia straznika. Kompilator zig potrafi podlozyc wlasna, stala. */
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>
#include <unistd.h>
__attribute__((visibility("hidden"))) unsigned long __stack_chk_guard = 0x000aff0dUL;
__attribute__((visibility("hidden"), noreturn)) void __stack_chk_fail(void) {
    static const char msg[] = "*** naruszony stos, program zatrzymany ***\n";
    if (write(2, msg, sizeof msg - 1)) {}
    abort();
}
__attribute__((constructor(101), no_stack_protector)) static void guard_init(void) {
    const unsigned char *seed = (const unsigned char *)getauxval(AT_RANDOM);
    if (!seed) return;
    unsigned long g = 0;
    for (unsigned i = 0; i < sizeof g; i++) g = g << 8 | seed[i];
    __stack_chk_guard = g & ~0xffUL; /* zerowy bajt zatrzymuje kopiowanie napisow */
}
