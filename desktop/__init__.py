"""Framebuffer ownership and PyShell desktop entry points."""

import pyhal, sys, gc


def install(context):
    context.desktop = None

    def start(name=None):
        if context.desktop:
            if name:
                context.desktop.launch(name)
            return
        try:
            from desktop.session import Desktop

            context.stdout.graphical = True
            context.desktop = Desktop(context)
            context.desktop.loop(name)
        except Exception as error:
            __import__("traceback").print_exception(error)
            context.log.log("ERROR", "Desktop stopped: " + str(error))
        # Restore text on logout and recoverable errors. A fatal exception
        # escaping the supervisor must leave the last desktop frame intact.
        if context.desktop:
            for window in context.desktop.windows[:]:
                context.desktop.remove(window)
        context.desktop = None
        context.stdout.graphical = False
        context.stdout.clear()
        gc.collect()
        context.log.log("INFO", "Text console restored")

    def launch(name):
        def command(argv, c):
            if argv:
                raise ValueError("no arguments expected")
            start(name)

        return command

    def info(argv, c):
        c.stdout.write(context.desktop.info() if context.desktop else "Text mode, desktop inactive\n")

    def logout(argv, c):
        if context.desktop:
            context.desktop.logout()

    context.commands.update({"startdesktop": launch(None), "desktop-info": info, "logout": logout})
    try:
        from applications.registry import registry

        for spec in registry:
            context.commands[spec[0]] = launch(spec[0])
    except Exception as err:
        __import__("traceback").print_exception(err)
        context.log.log("ERROR", "Application registry: " + str(err))
    if not pyhal.input_info()[3] and pyhal.framebuffer()[0]:
        start()
