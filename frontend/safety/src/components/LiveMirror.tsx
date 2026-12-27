import { useEffect, useRef } from 'react';

/** A running camera, for showing it on another page as well. */
export interface RunningCamera {
  cameraId: string;
  stream: MediaStream;
  boxes: HTMLCanvasElement;
}

/** The same live picture and boxes as on the Live cameras page. That page goes on sending the pictures to the models. */
export function LiveMirror({ camera }: { camera: RunningCamera }) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.srcObject = camera.stream;
    video.play().catch(() => {});
    let handle = 0;
    const copy = () => {
      handle = requestAnimationFrame(copy);
      const { boxes } = camera;
      const canvas = canvasRef.current;
      const ctx = canvas?.getContext('2d');
      if (!canvas || !ctx || !boxes.width || !boxes.height) return;
      canvas.width = boxes.width; // this also empties it
      canvas.height = boxes.height;
      ctx.drawImage(boxes, 0, 0);
    };
    copy();
    return () => {
      cancelAnimationFrame(handle);
      video.srcObject = null;
    };
  }, [camera]);

  return (
    <div className="screen">
      <video ref={videoRef} muted playsInline className="fill" aria-label="Live camera" />
      <canvas ref={canvasRef} className="fill" />
      <span className="live-badge">
        <i />
        Live
      </span>
    </div>
  );
}
