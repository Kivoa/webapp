import logging
import os
import uuid

import boto3
from flask import (Flask, flash, redirect, render_template, request,
                   send_from_directory, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 单个文件最大 5MB

BUCKET = os.environ.get("S3_BUCKET")          # 服务器上会设置，本地不设置
REGION = os.environ.get("AWS_REGION", "ap-northeast-1")
ALLOWED = {"png", "jpg", "jpeg", "gif", "webp"}
LOCAL_DIR = "local_uploads"

s3 = boto3.client("s3", region_name=REGION) if BUCKET else None
if not BUCKET:
    os.makedirs(LOCAL_DIR, exist_ok=True)

# 日志：在 gunicorn 下，写进 gunicorn 的 error 日志文件；本地则打印到屏幕
log = logging.getLogger("webapp")
gunicorn_logger = logging.getLogger("gunicorn.error")
if gunicorn_logger.handlers:
    log.handlers = gunicorn_logger.handlers
    log.setLevel(logging.INFO)
else:
    logging.basicConfig(level=logging.INFO)


def allowed(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED


@app.route("/health")
def health():
    # 给 ALB 做健康检查用
    return "ok", 200


@app.route("/")
def index():
    images = []
    if BUCKET:
        resp = s3.list_objects_v2(Bucket=BUCKET, Prefix="uploads/", MaxKeys=50)
        objs = sorted(resp.get("Contents", []),
                      key=lambda o: o["LastModified"], reverse=True)
        for obj in objs:
            # 桶是私有的，所以生成一个 10 分钟有效的临时链接来显示图片
            url = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": BUCKET, "Key": obj["Key"]},
                ExpiresIn=600,
            )
            images.append(url)
    else:
        for name in sorted(os.listdir(LOCAL_DIR), reverse=True):
            images.append(url_for("local_file", name=name))
    return render_template("index.html", images=images)


@app.route("/local/<name>")
def local_file(name):
    return send_from_directory(LOCAL_DIR, name)


@app.route("/upload", methods=["POST"])
def upload():
    f = request.files.get("image")
    if not f or f.filename == "" or not allowed(f.filename):
        flash("请选择 png / jpg / gif / webp 图片")
        return redirect(url_for("index"))

    ext = f.filename.rsplit(".", 1)[1].lower()
    key = f"uploads/{uuid.uuid4().hex}.{ext}"   # 随机文件名，避免重名和特殊字符
    if BUCKET:
        s3.upload_fileobj(f, BUCKET, key, ExtraArgs={"ContentType": f.mimetype})
    else:
        f.save(os.path.join(LOCAL_DIR, key.split("/")[1]))

    ip = request.headers.get("X-Forwarded-For", request.remote_addr)
    log.info("uploaded key=%s ip=%s", key, ip)
    flash("上传成功")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True, port=5000)