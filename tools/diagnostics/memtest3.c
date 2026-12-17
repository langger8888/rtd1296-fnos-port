#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <time.h>

static size_t PAGE = 4096;

static uint64_t make_pat(size_t idx, int salt) {
    uint64_t x = 0x9E3779B97F4A7C15ULL * (uint64_t)(idx + 1) ^ (0xDEADBEEFCAFEBABEULL + (uint64_t)salt);
    x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33;
    return x;
}
static uint64_t get_pfn(int pm, void *addr) {
    uint64_t ent = 0;
    if (pread(pm, &ent, 8, ((uintptr_t)addr / PAGE) * 8) != 8) return 0;
    if (!(ent & (1ULL << 63))) return 0;
    return ent & ((1ULL << 55) - 1);
}
static void dc_civac(void *a) {
    asm volatile("dc civac, %0" :: "r"(a) : "memory");
    asm volatile("dsb sy" ::: "memory");
    asm volatile("isb" ::: "memory");
}
static int check_page(volatile uint64_t *q, size_t i, uint64_t *got0, uint64_t *exp0) {
    uint64_t pat = make_pat(i, 1);
    int bad = 0;
    for (size_t j = 0; j < PAGE / 8; j++) {
        uint64_t exp = pat ^ (j * 0x1000193ULL);
        uint64_t got = q[j];
        if (got != exp) { if (!bad) { *got0 = got; *exp0 = exp; } bad++; }
    }
    return bad;
}
static inline uint64_t rdtsc_like(void) {
    uint64_t v; asm volatile("mrs %0, cntvct_el0" : "=r"(v)); return v;
}

int main(int argc, char **argv) {
    size_t mb = argc > 1 ? (size_t)atoll(argv[1]) : 3350;
    size_t bytes = mb << 20, npages = bytes / PAGE;
    fprintf(stderr, "memtest3: %zu MB\n", mb);
    int pm = open("/proc/self/pagemap", O_RDONLY);
    // cache thrash buffer 16MB
    void *thrash = mmap(NULL, 16 << 20, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_POPULATE, -1, 0);
    if (thrash != MAP_FAILED) memset(thrash, 0x5a, 16 << 20);

    void *p = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED) { perror("mmap"); return 2; }
    fprintf(stderr, "mapped %p\n", p);
    struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
    for (size_t i = 0; i < npages; i++) {
        volatile uint64_t *q = (volatile uint64_t *)((char *)p + i * PAGE);
        uint64_t pat = make_pat(i, 1);
        for (size_t j = 0; j < PAGE / 8; j++) q[j] = pat ^ (j * 0x1000193ULL);
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    fprintf(stderr, "write done %.2fs\n", (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9);

    // Pass 1: verify as is
    size_t errpages = 0, first_i = (size_t)-1, last_i = 0;
    uint64_t minb = ~0ULL, maxb = 0, firstp = 0, lastp = 0;
    size_t bucket[256]; memset(bucket, 0, sizeof(bucket));
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (size_t i = 0; i < npages; i++) {
        volatile uint64_t *q = (volatile uint64_t *)((char *)p + i * PAGE);
        uint64_t g0 = 0, e0 = 0;
        int bad = check_page(q, i, &g0, &e0);
        if (bad) {
            uint64_t pfn = get_pfn(pm, (void *)q);
            errpages++;
            if (first_i == (size_t)-1) { first_i = i; firstp = pfn; }
            last_i = i; lastp = pfn;
            if (pfn < minb) minb = pfn; if (pfn > maxb) maxb = pfn;
            bucket[pfn >> 14]++;
            if (errpages <= 2) {
                fprintf(stderr, "BAD i=%zu pfn=0x%llx bad=%d exp=%016llx got=%016llx\n",
                        i, (unsigned long long)pfn, bad, (unsigned long long)e0, (unsigned long long)g0);
                // A: read again immediate
                uint64_t gA=0,eA=0; int bA = check_page(q, i, &gA, &eA);
                fprintf(stderr, "  A immediate reread bad=%d got=%016llx\n", bA, (unsigned long long)gA);
                // B: dc civac then reread (DRAM)
                dc_civac((void *)q);
                uint64_t gB=0,eB=0; int bB = check_page(q, i, &gB, &eB);
                fprintf(stderr, "  B after dc_civac bad=%d got=%016llx pfn=0x%llx\n", bB, (unsigned long long)gB, (unsigned long long)get_pfn(pm,(void*)q));
                // C: read 4 words after each civac
                for (size_t j = 0; j < 4; j++) {
                    dc_civac((void *)(q + j));
                    fprintf(stderr, "  C word[%zu]=%016llx\n", j, (unsigned long long)q[j]);
                }
                // D: rewrite one page, civac all, reread
                uint64_t pat = make_pat(i, 1);
                for (size_t j = 0; j < PAGE/8; j++) q[j] = pat ^ (j*0x1000193ULL);
                for (size_t j = 0; j < PAGE/8; j += 8) dc_civac((void *)(q + j));
                uint64_t gD=0,eD=0; int bD = check_page(q, i, &gD, &eD);
                fprintf(stderr, "  D rewrite+civac bad=%d got=%016llx\n", bD, (unsigned long long)gD);
                // E: write 0x1122..., civac, read
                for (size_t j = 0; j < PAGE/8; j++) q[j] = 0x1122334455667788ULL ^ j;
                dc_civac((void *)q);
                fprintf(stderr, "  E write1122+civac q0=%016llx q1=%016llx q[511]=%016llx\n",
                        (unsigned long long)q[0], (unsigned long long)q[1], (unsigned long long)q[511]);
            }
        }
        if ((i & 0x3FFFF) == 0 && i) fprintf(stderr, "verify %zu MB err=%zu\n", (i*PAGE)>>20, errpages);
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    fprintf(stderr, "VERIFY done %.2fs errpages=%zu first_i=%zu last_i=%zu\n",
            (t1.tv_sec-t0.tv_sec)+(t1.tv_nsec-t0.tv_nsec)/1e9, errpages, first_i, last_i);
    if (errpages) {
        fprintf(stderr, "BADPFN min=0x%llx max=0x%llx first=0x%llx last=0x%llx\n",
                (unsigned long long)minb, (unsigned long long)maxb,
                (unsigned long long)firstp, (unsigned long long)lastp);
        for (int b = 0; b < 256; b++)
            if (bucket[b]) fprintf(stderr, "BUCKET idx=%d (%d MB region) err=%zu\n", b, b*64, bucket[b]);
    }
    fprintf(stderr, "memtest3 done\n");
    return 0;
}
