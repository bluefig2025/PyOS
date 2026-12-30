/* OVMF fixture only. Leave a single occupied page in PyKernel's preferred
 * range before starting the unmodified loader from the same temporary FAT. */
#include <efi.h>
#include <efilib.h>

EFI_STATUS efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *st) {
  InitializeLib(image, st);
  EFI_BOOT_SERVICES *bs = st->BootServices;
  EFI_LOADED_IMAGE *loaded;
  EFI_GUID li = LOADED_IMAGE_PROTOCOL;
  EFI_STATUS status = uefi_call_wrapper(bs->HandleProtocol, 3, image, &li,
                                        (void **)&loaded);
  if (EFI_ERROR(status))
    return status;
  EFI_PHYSICAL_ADDRESS page = 0x05000000;
  status = uefi_call_wrapper(bs->AllocatePages, 4, AllocateAddress,
                             EfiLoaderData, 1, &page);
  if (EFI_ERROR(status))
    return status;
  Print(L"TEST reserved page at 80 MiB\r\n");
  EFI_DEVICE_PATH *path = FileDevicePath(loaded->DeviceHandle,
                                         L"\\EFI\\BOOT\\PYOS.EFI");
  EFI_HANDLE child;
  if (!path)
    return EFI_OUT_OF_RESOURCES;
  status = uefi_call_wrapper(bs->LoadImage, 6, FALSE, image, path, NULL, 0,
                             &child);
  if (EFI_ERROR(status))
    return status;
  return uefi_call_wrapper(bs->StartImage, 3, child, NULL, NULL);
}
