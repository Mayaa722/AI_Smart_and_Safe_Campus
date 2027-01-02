import { useState } from 'react';
import { apiFetch } from '../api';
import type { VideoUploadItem } from '../types';

/** The upload form. It belongs to the whole Security area, so an upload goes on when the page changes. */
export function useUploader(onAdded: (upload: VideoUploadItem, first: boolean) => void, toast: (text: string) => void) {
  const [files, setFiles] = useState<File[]>([]);
  const [place, setPlace] = useState('');
  const [progress, setProgress] = useState('');
  const [error, setError] = useState('');

  const upload = async () => {
    const location = place.trim();
    if (!files.length || !location || progress) return;
    setError('');
    const left = [...files];
    const total = left.length;
    try {
      while (left.length) {
        const number = total - left.length + 1;
        setProgress(total === 1 ? `Uploading ${left[0].name}` : `Uploading ${number} of ${total}: ${left[0].name}`);
        const form = new FormData();
        form.append('file', left[0]);
        form.append('location', location);
        const created = await apiFetch<VideoUploadItem>('/safety/uploads', { method: 'POST', body: form });
        onAdded(created, number === 1);
        left.shift();
        setFiles([...left]);
      }
      setPlace('');
      toast(total === 1 ? 'Uploaded. The models are checking it now.' : `${total} videos uploaded. They are checked one after another.`);
    } catch (err) {
      // The videos that were not sent stay chosen.
      setError(`${left[0]?.name}: ${(err as Error).message}`);
    } finally {
      setProgress('');
    }
  };

  return { files, setFiles, place, setPlace, progress, error, upload };
}
export type Uploader = ReturnType<typeof useUploader>;
