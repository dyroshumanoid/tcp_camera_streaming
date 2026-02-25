#!/usr/bin/env python

import cv2
import numpy as np
import socket
import struct
import subprocess
from v4l2py import Device
import av
import time
from fractions import Fraction

# ================= CONFIGURATION =================
ADDR = '10.112.1.144'
PORT = 12345         

SERIAL_L = '1E328E0B'
SERIAL_R = '322F8B0B'

CAM_W = 1280 
CAM_H = 720

STREAM_W = CAM_W * 2
STREAM_H = CAM_H
FPS = 60
BITRATE = 30_000_000  

class BenchmarkTimer():
    def __init__(self, max_len = 60, prefix='') -> None:
        self.max_len = max_len
        self.dts = np.zeros(max_len)
        self.idx = 0
        self.prefix = prefix
        self.start_time = 0

    def save_time(self, dt):
        self.dts[self.idx] = dt
        self.idx += 1
        if self.idx == self.max_len:
            self.idx = 0

    def start(self):
        self.start_time = time.time()

    def check(self):
        dt = time.time() - self.start_time
        self.save_time(dt)


def get_camera(serial_num):
    for i in range(20):
        try:
            cmd = f"/bin/udevadm info --name=/dev/video{i} | grep SERIAL_SHORT | cut -d '=' -f2"
            try:
                serial_out = subprocess.check_output(cmd, shell=True, text=True).strip()
            except:
                continue
            
            if serial_out == serial_num:
                dev = Device.from_id(i)
                dev.video_capture.set_format(CAM_W, CAM_H, 'MJPG')
                return dev
        except Exception:
            pass
    return None

def main():
    print("Stereo Camera Initialization...")
    cam_l = get_camera(SERIAL_L)
    cam_r = get_camera(SERIAL_R)

    if not cam_l or not cam_r:
        print("Error: Could not find both cameras. Check serials and connection.")
        return

    print("Both cameras found. Connecting to PICO...")

    client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        client_socket.connect((ADDR, PORT))
        print(f"Connected to {ADDR}:{PORT}")
    except Exception as e:
        print(f"Connection error: {e}")
        return

    # H.264 Encoder 세팅 (최종 해상도인 2560x720 기준)
    codec = av.CodecContext.create('libx264', 'w')
    codec.width = STREAM_W
    codec.height = STREAM_H
    codec.framerate = FPS
    codec.time_base = Fraction(1, FPS)
    codec.pix_fmt = 'yuv420p'
    codec.bit_rate = BITRATE
    codec.options = {
        'preset': 'superfast',
        'tune': 'zerolatency',
        'profile': 'high',
        'x264-params': 'keyint=60:vbv-maxrate=40000:vbv-bufsize=80000'
    }
    codec.open()

    iter_l = iter(cam_l)
    iter_r = iter(cam_r)
    b = BenchmarkTimer(prefix='Stereo')

    print("Streaming started. Press Ctrl+C to stop.")
    try:
        while True:
            # 1. 좌/우 프레임 획득
            frame_l = next(iter_l)
            frame_r = next(iter_r)

            if not frame_l or not frame_r:
                continue

            buf_l = np.frombuffer(frame_l, dtype=np.uint8)
            img_l = cv2.imdecode(buf_l, cv2.IMREAD_COLOR)

            buf_r = np.frombuffer(frame_r, dtype=np.uint8)
            img_r = cv2.imdecode(buf_r, cv2.IMREAD_COLOR)

            if img_l is None or img_r is None:
                continue

            img_r = cv2.flip(img_r, -1) 

            combined_img = np.hstack((img_l, img_r))

            av_frame = av.VideoFrame.from_ndarray(combined_img, format='bgr24')
            av_frame = av_frame.reformat(format='yuv420p')

            b.start()
            packets = codec.encode(av_frame)
            b.check()

            for packet in packets:
                data = packet.to_bytes()
                size = len(data)
                try:
                    client_socket.sendall(struct.pack(">L", size) + data)
                except:
                    print('error sending packet')
                    break
                    
    except KeyboardInterrupt:
        print('shutdown...')
    finally:
        client_socket.close()

if __name__ == "__main__":
    main()