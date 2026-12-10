import getpass

import pymysql

host = input('RDS 终端节点（Endpoint）: ').strip()
admin_user = input('管理员账号 [admin]: ').strip() or 'admin'
admin_pw = getpass.getpass('管理员密码: ')
app_user = input('应用账号 [webapp]: ').strip() or 'webapp'
app_pw = getpass.getpass('给应用账号新设一个密码（只用字母和数字）: ')

conn = pymysql.connect(host=host, user=admin_user, password=admin_pw,
                       charset='utf8mb4', connect_timeout=5, autocommit=True)
with conn.cursor() as cur:
    cur.execute('CREATE DATABASE IF NOT EXISTS webapp DEFAULT CHARACTER SET utf8mb4')
    cur.execute("CREATE USER IF NOT EXISTS %s@'%%' IDENTIFIED BY %s", (app_user, app_pw))
    cur.execute("GRANT SELECT, INSERT ON webapp.* TO %s@'%%'", (app_user,))
    cur.execute('USE webapp')
    cur.execute('''CREATE TABLE IF NOT EXISTS images (
        id INT AUTO_INCREMENT PRIMARY KEY,
        s3_key VARCHAR(255) NOT NULL,
        original_name VARCHAR(255) NOT NULL,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) DEFAULT CHARSET=utf8mb4''')
    cur.execute('SHOW TABLES')
    print('webapp 库里的表：', [row[0] for row in cur.fetchall()])
conn.close()