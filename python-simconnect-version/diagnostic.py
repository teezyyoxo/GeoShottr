import sys
from main import main
if __name__=="__main__":
    sys.argv.append("--self-test")
    raise SystemExit(main())
