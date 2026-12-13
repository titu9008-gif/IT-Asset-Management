"""Loads database/it_asset_management.sql once (skips if tables already exist)."""
import os, pymysql
from pathlib import Path
name = os.getenv('DB_NAME', 'itams_complete')
conn = pymysql.connect(host=os.getenv('DB_HOST'), port=int(os.getenv('DB_PORT', '3306')),
    user=os.getenv('DB_USER'), password=os.getenv('DB_PASSWORD', ''),
    client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS, autocommit=True)
cur = conn.cursor()
cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
cur.execute(f"SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=%s AND table_name='departments'", (name,))
if cur.fetchone()[0]:
    print('ITAMS tables already exist - skipping import.')
else:
    sql = (Path(__file__).parent / 'it_asset_management.sql').read_text(encoding='utf-8')
    cur.execute(sql)
    while cur.nextset():
        pass
    print('ITAMS schema and demo data imported.')
conn.close()
