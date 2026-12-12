"""Reduce a private trace to the public allowlist."""
import json,sys
from pathlib import Path
if not __debug__: raise SystemExit("assertions required")
lines=Path(sys.argv[1]).read_text().split("\n")
rows={r["case"]:r for r in (json.loads(s[3:]) for s in lines if s.startswith("I3="))}
assert len(rows)==11 and "post-probe stub hits 0" in lines
for expected in ("runner restore True 1","runner nel True 1",
                 "precision 100.000 1.0 True","precision 99.9999999999999999 1.0 False"):
    assert expected in lines
assert rows["found"]["outputs"]==rows["miss"]["outputs"]
assert rows["found"]["file_sha256"]==rows["miss"]["file_sha256"]
assert rows["nel"]["outputs"][-1][-1]=="A\x85B"
print("case","review_calls_F1_probe","file_ok","final_review","verification","stage1","cli","file_sha256",sep="\t")
for key in ("withdraw","restore","nel","found","miss","3999","4000","4001","31999","32000","32001"):
    row=rows[key]
    if key in ("4001","32001"):
        assert row["dispatch"]==0
        print(key,0,"-","-","unverified","-","-","-",sep="\t")
        continue
    assert row["original"] and row["order"]=="RWRWR" and row["cli"]==0
    assert row["file_ok"]==(key not in ("found","miss"))
    assert row["stage1"]==([] if key=="found" else [True])
    print(key,1,row["file_ok"],row["record"]["final_recheck"],row["verification"],
          "approved" if row["stage1"] else "-",row["cli"],row["file_sha256"],sep="\t")
