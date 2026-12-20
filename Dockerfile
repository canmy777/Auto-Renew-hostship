FROM python:3.12-alpine
RUN pip install --no-cache-dir Pillow && apk add --no-cache tzdata
ENV TZ=Asia/Shanghai DATA_DIR=/data PORT=8080
WORKDIR /app
COPY app.py hostship_renew.py /app/
VOLUME /data
EXPOSE 8080
CMD ["python3", "app.py"]
