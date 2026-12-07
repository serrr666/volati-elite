import argparse



def main():
    if "--no-browser" not in __import__("sys").argv and "--web" not in __import__("sys").argv:
        from .desktop import main as desktop_main
        return desktop_main()
    parser = argparse.ArgumentParser(description="volati elite — local memory forensics workbench")
    parser.add_argument("--web",action="store_true")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    from . import db
    from .local_server import serve
    return serve(db.DATA,args.port,log_level='info')


if __name__ == "__main__":
    raise SystemExit(main())
