import { useEffect, useRef } from 'react';
import { drawBoxes, type Box, type PeopleName } from '../lib/boxes';

/** A running camera, for showing it on another page as well. */
export interface RunningCamera {
  cameraId: string;
  stream: MediaStream;
  /** What the model saw on the newest checked picture */
  seen: { current: { width: number; height: number; boxes: Box[]; peopleName: PeopleName } };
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
    const draw = () => {
      handle = requestAnimationFrame(draw);
      drawBoxes(canvasRef.current, camera.seen.current, camera.seen.current.boxes, camera.seen.current.peopleName);
    };
    draw();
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
