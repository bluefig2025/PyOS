"""Framebuffer ownership and PyShell desktop entry points."""

import pyhal, sys, gc


def install(context):
    context.desktop = None

    def start(name=None):
        if context.desktop:
            if name:
                context.desktop.launch(name)
            return
        failed = False
        try:
            from desktop.session import Desktop
            from kernel.elf import available

            if available() and pyhal.input_info()[3] != 2:
                from desktop.xdesktop import XDesktop as Desktop
            elif pyhal.app(7) and not available():
                context.log.log(
                    "WARNING", "Live application volume unavailable, starting the classic desktop"
                )

            context.stdout.graphical = True
            context.desktop = Desktop(context)
            context.desktop.loop(name)
        except Exception as error:
            __import__("traceback").print_exception(error)
            failed = True
            context.log.log("ERROR", "Desktop stopped: " + str(error))
        # Restore text on logout and recoverable errors. A fatal exception
        # escaping the supervisor must leave the last desktop frame intact.
        if context.desktop:
            if getattr(context.desktop, "x11", False):
                context.desktop.shutdown_session()
            for window in context.desktop.windows[:]:
                context.desktop.remove(window)
        context.desktop = None
        context.stdout.graphical = False
        context.stdout.clear()
        if failed:
            context.stdout.write("\n".join(context.log.entries[-12:])+"\n")
        gc.collect()
        context.log.log("INFO", "Text console restored")

    def launch(name):
        def command(argv, c):
            if argv:
                raise ValueError("no arguments expected")
            start(name)

        return command

    def info(argv, c):
        c.stdout.write(
            context.desktop.info() if context.desktop else "Text mode, desktop inactive\n"
        )

    def logout(argv, c):
        if context.desktop:
            context.desktop.logout()

    context.commands.update({"startdesktop": launch(None), "desktop-info": info, "logout": logout})
    try:
        from applications.registry import registry

        from desktop.tools import TOOLS,admin_command
        def browser(argv, c):
            if len(argv) > 1 or not getattr(c.desktop, "x11", False):
                raise ValueError("Use pybrowser [URL] on the X desktop")
            c.desktop.launch("pybrowser", argv[0] if argv else None)

        if context.fs.exists("/bin/pybrowser"):
            context.commands["pybrowser"] = browser
        context.commands["pyadmin"]=admin_command
        for key in TOOLS:context.commands[key]=launch(key)
        for spec in registry:
            context.commands[spec[0]] = launch(spec[0])
    except Exception as err:
        __import__("traceback").print_exception(err)
        context.log.log("ERROR", "Application registry: " + str(err))
    if not getattr(context,"recovery",False) and pyhal.input_info()[3] != 1 and pyhal.framebuffer()[0]:
        start("pyinstaller" if pyhal.boot_info()[0] & 1024 else None)
