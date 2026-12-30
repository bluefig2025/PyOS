/* Only use the firmware console before the final memory-map handshake. */
static int automated, menu_request, host_reset;
static char params[192];
static int equals(const char *a, const char *b) {
  while (*a && *a == *b) {
    ++a;
    ++b;
  }
  return *a == *b;
}

static int parse_options(boot_info *b, const char *line) {
  unsigned flags = 0, len = 0;
  char token[192];
  while (*line) {
    if (*line == ' ') {
      ++line;
      continue;
    }
    len = 0;
    while (*line && *line != ' ') {
      if (len == sizeof(token) - 1)
        return 0;
      token[len++] = *line++;
    }
    token[len] = 0;
    if (equals(token, "verbose"))
      flags |= VERBOSE;
    else if (equals(token, "safe_graphics"))
      flags |= SAFE_GOP;
    else if (equals(token, "text"))
      flags |= TEXT;
    else if (equals(token, "nosmp") || equals(token, "maxcpus=1"))
      flags |= SINGLE;
    else if (equals(token, "noautofs"))
      flags |= NO_AUTO;
    else if (equals(token, "hardware_probe"))
      flags |= PROBE;
    else if (equals(token, "nousb"))
      flags |= NO_USB;
    else if (equals(token, "notouch"))
      flags |= NO_TOUCH;
    else if (equals(token, "nopowerbutton"))
      flags |= NO_POWER_BUTTON;
    else if (equals(token, "pad=basic"))
      flags |= PAD_BASIC;
    else if (equals(token, "readonly"))
      flags |= PROTECT | NO_AUTO;
    else if (equals(token, "ramboot=minimal"))
      flags |= MIN_RAM | TEXT | PROTECT | NO_AUTO;
    else if (equals(token, "ramboot=full") || equals(token, "ramboot"))
      flags |= FULL_RAM | PROTECT | NO_AUTO;
    else if (equals(token, "chromebook"))
      flags |= SAFE_GOP | SINGLE | VERBOSE | PROTECT | NO_AUTO | PROBE;
    else if (equals(token, "sdcard"))
      flags |= 32768 | NO_AUTO;
    else if (equals(token, "emmc"))
      flags |= 65536 | NO_AUTO;
    else if (equals(token, "nvme"))
      flags |= 8192 | NO_AUTO;
    else if (equals(token, "nvme_test") && automated && !menu_request)
      flags |= 8192 | 16384 | NO_AUTO;
    else if (equals(token, "installer"))
      flags |= INSTALL | NO_AUTO;
    else
      return 0;
  }
  if ((flags & 32768) && (flags & 65536))
    return 0;
  if ((flags & PROTECT) && (flags & (8192 | 32768 | 65536)))
    return 0;
  if (((flags & MIN_RAM) && (flags & FULL_RAM)) ||
      ((flags & INSTALL) && (flags & (TEXT | PROTECT))))
    return 0;
  b->flags = flags;
  return 1;
}

static void copy_args(const char *args) {
  unsigned i = 0;
  while (args[i] && i < sizeof(params) - 1) {
    params[i] = args[i];
    ++i;
  }
  params[i] = 0;
}

static void menu(EFI_SYSTEM_TABLE *st, boot_info *b, int graphical, int usb,
                 int extracted) {
  const char *labels[] = {
      "Start PyOS",           "Safe graphics",
      "Load system into RAM", "Chromebook compatibility",
      "Text console",         "Verbose diagnostics",
      "Minimal RAM console",  "Open installer (requires confirmation)"};
  const char *lines[] = {"",
                         "safe_graphics",
                         "ramboot=full",
                         "chromebook ramboot=full",
                         "text",
                         "verbose hardware_probe",
                         "ramboot=minimal verbose",
                         "installer"};
  const char *help[] = {
      "Use live media on demand.",
      "Prefer 800x600 GOP and a plain background.",
      "Copy the full archive before leaving UEFI. No disk mounts.",
      "Safe graphics, no internal disks, one CPU, full RAM, USB input.",
      "Start the console without X.",
      "Print boot and device inventory.",
      "Use the built-in console without application storage.",
      "Open the installer UI. No installation starts automatically."};
  int selected = 0, count = graphical ? 8 : 7;
  if (automated && !menu_request)
    goto accept;
  if (extracted) {
    lines[0] = "ramboot=full";
    help[0] = "Extracted USB detected. Load the X desktop into protected RAM.";
    copy_args(lines[0]);
  }
  // A real USB test should never time out into automatic disk discovery.
  int manual_usb = usb && !automated;
  if (manual_usb) {
    selected = graphical ? 3 : 6;
    copy_args(lines[selected]);
  }
  if (!st->ConIn || !st->ConOut)
    goto accept;
  int ticks = manual_usb ? 0 : 50, edit = 0, redraw = 1;
  logline("PyOS boot menu\r\n");
  for (;;) {
    if (redraw) {
      uefi_call_wrapper(st->ConOut->ClearScreen, 1, st->ConOut);
      Print(L"PyOS 26.0    /    UEFI x86-64\r\n\r\n");
      if (*b->product || *b->board)
        Print(L"System: %a  Board: %a\r\n", b->product, b->board);
      for (int i = 0; i < count; ++i)
        Print(L" %c %d   %a\r\n", i == selected ? '>' : ' ', i + 1, labels[i]);
      Print(L"\r\nOptions: %a\r\n", params[0] ? params : "on-demand");
      Print(L"Arrows or number: select    E: edit    Enter: boot    Esc: "
            L"reset\r\n");
      Print(L"%a\r\n", help[selected]);
      if (edit)
        Print(L"Edit options (Enter to boot): %a", params);
      else if (ticks > 0)
        Print(L"Automatic boot in %d seconds. +/- changes timeout.",
              (ticks + 9) / 10);
      else
        Print(L"Waiting for Enter. Automatic boot is off.");
      redraw = 0;
    }
    EFI_INPUT_KEY k;
    EFI_STATUS status =
        uefi_call_wrapper(st->ConIn->ReadKeyStroke, 2, st->ConIn, &k);
    if (EFI_ERROR(status)) {
      uefi_call_wrapper(st->BootServices->Stall, 1, 100000);
      if (ticks > 0 && --ticks == 0)
        break;
      if (ticks > 0 && !(ticks % 10))
        redraw = 1;
      continue;
    }
    unsigned ch = k.UnicodeChar;
    redraw = 1;
    if (!edit && (ch == '+' || ch == '-')) {
      ticks += ch == '+' ? 10 : -10;
      if (ticks < 0)
        ticks = 0;
      if (ticks > 300)
        ticks = 300;
      continue;
    }
    ticks = 0;
    if (ch == 13) {
      if (parse_options(b, params))
        break;
      Print(
          L"\r\nInvalid or conflicting boot options. Press E to correct.\r\n");
      logline("Invalid boot parameters\r\n");
      uefi_call_wrapper(st->BootServices->Stall, 1, 1200000);
      edit = 0;
    } else if (k.ScanCode == SCAN_ESC) {
      edit = 0;
      selected = 0;
      copy_args(lines[0]);
    } else if (edit) {
      unsigned n = 0;
      while (params[n])
        ++n;
      if (ch == 8 && n)
        params[n - 1] = 0;
      else if (ch >= 32 && ch <= 126 && n + 1 < sizeof(params)) {
        params[n] = ch;
        params[n + 1] = 0;
      }
    } else if (ch == 'e' || ch == 'E')
      edit = 1;
    else {
      if (k.ScanCode == SCAN_UP)
        selected = (selected + count - 1) % count;
      if (k.ScanCode == SCAN_DOWN)
        selected = (selected + 1) % count;
      if (ch >= '1' && ch < '1' + count)
        selected = ch - '1';
      copy_args(lines[selected]);
    }
  }
accept:
  if (!parse_options(b, params)) {
    logline("Invalid boot parameters; using protected text console\r\n");
    copy_args("text readonly");
    parse_options(b, params);
  }
  if (host_reset)
    b->flags |= HOST_RESET;
  if (b->flags & TEXT || !graphical)
    b->text_only = 1;
  for (unsigned i = 0; i < sizeof(params); i++)
    b->params[i] = params[i];
  logline("Boot options: ");
  logline(params);
  logline("\r\n");
}
