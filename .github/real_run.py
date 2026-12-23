import asyncio
import json
import sys
import time
import traceback

from leadengine import jobs
from leadengine.cli import _bootstrap
from leadengine.db.models import Business, Job, utcnow
import leadengine.workers as w

LEADS = [
    {"place_id": "ChIJp9YnyKxZwokRTE-EUJrcJdI", "data_id": "0x89c259acc827d6a7:0xd225dc9a50844f4c", "dedupe_key": "2122931587|west40thplumbingandheating.info", "name": "West 40th Plumbing & Heating", "categories": ["Plumber"],
     "phone": "(212) 293-1587", "phone_norm": "2122931587", "website": "http://west40thplumbingandheating.info/", "domain": "west40thplumbingandheating.info", "address": "264 W 40th St, New York, NY 10018", "city": "New York", "state": "NY",
     "zip_code": "10018", "lat": 40.7556359, "lng": -73.9903278, "review_count": 0, "claimed": False,
     "google_maps_url": "https://www.google.com/maps/place/West+40th+Plumbing+%26+Heating/data=!4m7!3m6!1s0x89c259acc827d6a7:0xd225dc9a50844f4c!8m2!3d40.7556359!4d-73.9903278!16s%2Fg%2F1tyyy0pn!19sChIJp9YnyKxZwokRTE-EUJrcJdI?authuser=0&hl=en"},
]


def main() -> None:
    settings, sf = _bootstrap()
    with sf() as s:
        for x in LEADS:
            s.add(Business(**x, first_seen=utcnow(), last_seen=utcnow()))
        s.commit()
        ids = [b.id for b in s.query(Business).all()]
    print("leads", ids, sys.version, flush=True)
    hs = w.make_handlers(settings, sf)
    for kind, params in (("video", {"ids": ids, "length": "short"}), ("citation_plan", None)):
        if params is None:
            continue
        t = time.time()
        jid = jobs.enqueue(sf, kind, params)
        try:
            asyncio.run(jobs.JobRunner(sf, hs).run_once(jid))
        except BaseException:
            traceback.print_exc()
        with sf() as s:
            j = s.get(Job, jid)
            print(kind, j.status, j.error, round(time.time() - t), "s", flush=True)
            for line in j.progress or []:
                print("   ", line.encode("ascii", "replace").decode())
            print(json.dumps(j.result, default=str)[:1500])


main()
