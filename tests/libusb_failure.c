/* Failure injection for legacy SDK error handling; not used by runtime tools. */
#include <libusb.h>
#ifdef FAIL_DEVICE_LIST
ssize_t libusb_get_device_list(libusb_context *ctx, libusb_device ***list) {
    (void)ctx;
    *list = 0;
    return LIBUSB_ERROR_IO;
}
#else
int libusb_init(libusb_context **ctx) {
    *ctx = 0;
    return LIBUSB_ERROR_OTHER;
}
#endif
