import logging
import os
import uuid

import boto3
import pymysql
from flask import (Flask, flash, redirect, render_template, request,
                   send_from_directory, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-only-change-me')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 单个文件最大 5MB

BUCKET = os.environ.get('S3_BUCKET')          # 服务器上会设置，本地不设置
REGION = os.environ.get('AWS_REGION', 'ap-northeast-1')
ALLOWED = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
LOCAL_DIR = 'local_uploads'

# 数据库配置：本地不设置 DB_HOST 就不连数据库，行为和第 1 章一样
DB_HOST = os.environ.get('DB_HOST')
DB_NAME = os.environ.get('DB_NAME', 'webapp')
DB_USER = os.environ.get('DB_USER', 'webapp')
DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
if not DB_PASSWORD and os.environ.get('DB_PASSWORD_PARAM'):
    DB_PASSWORD = boto3.client('ssm', region_name=REGION).get_parameter(
        Name=os.environ['DB_PASSWORD_PARAM'], WithDecryption=True)['Parameter']['Value']

s3 = boto3.client('s3', region_name=REGION) if BUCKET else None
if not BUCKET:
    os.makedirs(LOCAL_DIR, exist_ok=True)

# 日志：在 gunicorn 下，写进 gunicorn 的 error 日志文件；本地则打印到屏幕
log = logging.getLogger('webapp')
gunicorn_logger = logging.getLogger('gunicorn.error')
if gunicorn_logger.handlers:
    log.handlers = gunicorn_logger.handlers
    log.setLevel(logging.INFO)
else:
    logging.basicConfig(level=logging.INFO)


def db_conn():
    # 每次请求新建一个连接，学习阶段够用；正式项目会用连接池
    return pymysql.connect(host=DB_HOST, user=DB_USER, password=DB_PASSWORD,
                           database=DB_NAME, charset='utf8mb4', connect_timeout=5,
                           autocommit=True, cursorclass=pymysql.cursors.DictCursor)


def allowed(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED


@app.route('/health')
def health():
    # 给 ALB 做健康检查用。故意不检查数据库：数据库故障时，不要让 ALB 把所有服务器都摘掉
    return 'ok', 200


@app.route('/dbcheck')
def dbcheck():
    # 手动验证数据库连通用，ALB 不会访问它
    if not DB_HOST:
        return 'db not configured', 200
    try:
        with db_conn() as conn, conn.cursor() as cur:
            cur.execute('SELECT 1 AS ok')
            cur.fetchone()
        return 'db ok', 200
    except Exception:
        log.exception('db check failed')
        return 'db error', 500


@app.route('/')
def index():
    images = []
    if BUCKET:
        if DB_HOST:
            # 有数据库：从数据库读最近 50 张图片的 S3 路径
            with db_conn() as conn, conn.cursor() as cur:
                cur.execute('SELECT s3_key FROM images ORDER BY id DESC LIMIT 50')
                keys = [row['s3_key'] for row in cur.fetchall()]
        else:
            resp = s3.list_objects_v2(Bucket=BUCKET, Prefix='uploads/', MaxKeys=50)
            objs = sorted(resp.get('Contents', []),
                          key=lambda o: o['LastModified'], reverse=True)
            keys = [o['Key'] for o in objs]
        for key in keys:
            # 桶是私有的，所以生成一个 10 分钟有效的临时链接来显示图片
            images.append(s3.generate_presigned_url(
                'get_object', Params={'Bucket': BUCKET, 'Key': key}, ExpiresIn=600))
    else:
        for name in sorted(os.listdir(LOCAL_DIR), reverse=True):
            images.append(url_for('local_file', name=name))
    return render_template('index.html', images=images)


@app.route('/local/<name>')
def local_file(name):
    return send_from_directory(LOCAL_DIR, name)


@app.route('/upload', methods=['POST'])
def upload():
    f = request.files.get('image')
    if not f or f.filename == '' or not allowed(f.filename):
        flash('请选择 png / jpg / gif / webp 图片')
        return redirect(url_for('index'))

    ext = f.filename.rsplit('.', 1)[1].lower()
    key = f'uploads/{uuid.uuid4().hex}.{ext}'   # 随机文件名，避免重名和特殊字符
    if BUCKET:
        s3.upload_fileobj(f, BUCKET, key, ExtraArgs={'ContentType': f.mimetype})
        if DB_HOST:
            # 图片传到 S3 之后，把信息记进数据库
            with db_conn() as conn, conn.cursor() as cur:
                cur.execute('INSERT INTO images (s3_key, original_name) VALUES (%s, %s)',
                            (key, f.filename[:255]))
    else:
        f.save(os.path.join(LOCAL_DIR, key.split('/')[1]))

    ip = request.headers.get('X-Forwarded-For', request.remote_addr)
    log.info('uploaded key=%s ip=%s', key, ip)
    flash('上传成功')
    return redirect(url_for('index'))


if __name__ == '__main__':
    app.run(debug=True, port=5000)