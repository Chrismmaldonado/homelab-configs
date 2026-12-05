import sqlite3
db = sqlite3.connect("/data/visits.db")
print("count", list(db.execute("select count(*) from visits")))
print("by_site", list(db.execute("select coalesce(nullif(site,''),'unknown'), count(*) from visits group by 1")))
print("latest", list(db.execute("select id,site,page_path,ip,ts from visits order by id desc limit 8")))
