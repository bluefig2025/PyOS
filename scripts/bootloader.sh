gcc -I/usr/include/efi -I/usr/include/efi/x86_64 -Ihal/include -fpic -fshort-wchar -mno-red-zone -fno-stack-protector -DEFI_FUNCTION_WRAPPER -c boot/uefi/main.c -o build/loader.o
ld -nostdlib -znocombreloc -T /usr/lib/elf_x86_64_efi.lds -shared -Bsymbolic /usr/lib/crt0-efi-x86_64.o build/loader.o -L/usr/lib -lefi -lgnuefi -o build/loader.so
objcopy -j .text -j .rodata -j .sdata -j .data -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc --target=efi-app-x86_64 build/loader.so build/BOOTX64.EFI
