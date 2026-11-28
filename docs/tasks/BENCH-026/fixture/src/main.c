#include <agon/mos.h>
#include <stdio.h>

int main(void)
{
    static const char witness[] = "FLASH smoke passed\n";
    FIL file;
    if (ffs_fopen(&file, "READY.TXT", FA_CREATE_NEW | FA_WRITE) != FR_OK) {
        puts("FLASH SMOKE FAIL: create");
        return 1;
    }
    unsigned written = ffs_fwrite(&file, witness, sizeof witness - 1);
    if (ffs_fclose(&file) != FR_OK || written != sizeof witness - 1) {
        puts("FLASH SMOKE FAIL: save");
        return 1;
    }
    puts("FLASH SMOKE PASS");
    return 0;
}
