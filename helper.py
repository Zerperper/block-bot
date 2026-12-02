"""Console helper the frozen loader runs for the phone link (the windowed exe gets no video):
BlockBotHelper.exe screen-server [--udid U] [--port P]
BlockBotHelper.exe pmd3 remote tunneld          (the admin tunnel)
"""
import asyncio
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    mode, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    sys.argv = [sys.argv[0]] + rest
    if mode == "screen-server":
        import screen_server
        asyncio.run(screen_server.main())
    elif mode == "pmd3":
        from pymobiledevice3.__main__ import main
        sys.exit(main())
    else:
        print(__doc__)
