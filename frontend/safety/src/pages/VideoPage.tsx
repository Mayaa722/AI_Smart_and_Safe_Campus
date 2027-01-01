import { FormEvent, useMemo, useRef, useState } from 'react';
import { post } from '../api';
import { Found } from '../components/Found';
import { Icon, LevelMark } from '../components/Icon';
import { PlacePicker } from '../components/PlacePicker';
import { ErrorNote } from '../components/Shell';
import { VideoStage } from '../components/VideoStage';
import { inReview, NAME } from '../lib/rules';
import { go, videoPath } from '../lib/route';
import type { Uploader } from '../lib/useUploader';
import type { IncidentItem, VideoUploadItem } from '../types';

interface Props {
  /** The chosen video, or undefined for the newest one */
  id?: string;
  seconds?: string;
  uploads: VideoUploadItem[];
  incidents: IncidentItem[];
  ready: boolean;
  hidden: string[];
  onHide: (id: string) => void;
  uploader: Uploader;
  reload: () => Promise<void>;
  toast: (text: string) => void;
}

const isRunning = (u: VideoUploadItem) => u.status === 'UPLOADED' || u.status === 'PROCESSING';

export function VideoPage({ id, seconds, uploads, incidents, ready, hidden, onHide, uploader, reload, toast }: Props) {
  const [error, setError] = useState('');
  const listed = uploads.filter((u) => !hidden.includes(u.upload_id));
  const chosen = id ? uploads.find((u) => u.upload_id === id) : (listed.find((u) => u.video_available !== false) ?? listed[0]);
  const found = chosen ? incidents.filter((i) => i.upload_id === chosen.upload_id) : [];
  const jump = useMemo(() => {
    const at = Number(seconds);
    return seconds !== undefined && Number.isFinite(at) ? { seconds: at } : null;
  }, [seconds]);

  const retry = async (upload: VideoUploadItem) => {
    setError('');
    try {
      await post(`/safety/uploads/${upload.upload_id}/process`);
      toast('It will be checked again.');
    } catch (err) {
      setError((err as Error).message);
    }
    await reload();
  };

  // What waits for a review comes first.
  const sorted = [...found].sort((a, b) => Number(inReview(b)) - Number(inReview(a)));
  const about = chosen && (
    <>
      {sorted.map((i) => (
        <Found key={i.incident_id} incident={i} />
      ))}
      {found.length === 0 && chosen.status === 'DONE' && (
        <div className="found">
          <LevelMark level="normal" size={30} />
          <div>
            <b>No incident was opened for this video</b>
            <p>{chosen.crowded ? 'It was crowded. A crowd is only shown.' : 'Nothing was found that needs a review.'}</p>
          </div>
        </div>
      )}
      {chosen.status === 'PROCESSING' && (
        <div className="checking" role="status">
          <b>
            {chosen.progress_percent}% checked{found.length === 0 && '. Nothing found so far'}
          </b>
          <Progress percent={chosen.progress_percent} />
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
    </>
  );

  return (
    <main>
      <div className="page-title">
        <div>
          <h1>Video analysis</h1>
          <p>Every video is checked for fire, smoke and violence at the same time.</p>
        </div>
      </div>
      <div className="video-grid">
        <section aria-label="Video">
          {chosen ? (
            <>
              <div className="video-name">
                <h2>{chosen.location}</h2>
                <p className="muted">{chosen.file_name}</p>
              </div>
              {chosen.status === 'FAILED' ? (
                <div className="stage">
                  <div className="screen">
                    <div className="screen-message">
                      <Icon name="close" size={34} />
                      <b>{chosen.failure_reason || 'The check failed'}</b>
                      <p>Try again, or upload the video in another format.</p>
                      {chosen.video_available !== false && (
                        <button type="button" className="button on-dark" onClick={() => retry(chosen)}>
                          <Icon name="refresh" />
                          Try again
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="stage-info">{about}</div>
                </div>
              ) : chosen.video_available === false ? (
                <div className="stage">
                  <div className="screen">
                    <div className="screen-message">
                      <Icon name="video" size={34} />
                      <b>This video is no longer stored</b>
                      <p>Its incidents and their pictures stay in the incident log.</p>
                    </div>
                  </div>
                  <div className="stage-info">{about}</div>
                </div>
              ) : (
                <VideoStage key={chosen.upload_id} upload={chosen} jump={jump}>
                  {about}
                </VideoStage>
              )}
            </>
          ) : (
            <div className="screen">
              <div className="screen-message">
                <Icon name="video" size={34} />
                <b>{!ready ? 'Loading' : id ? 'This video does not exist' : uploader.progress ? 'Uploading your video' : uploader.files.length ? 'Your video is not uploaded yet' : 'No video yet'}</b>
                {ready && !id && !uploader.progress && (
                  <p>
                    {uploader.files.length
                      ? 'Choose or write where it was filmed, then press “Upload and check”.'
                      : 'Choose a video on the right to check it.'}
                  </p>
                )}
              </div>
            </div>
          )}
        </section>
        <aside>
          <UploadForm uploader={uploader} />
          <section className="video-list">
            <h2>Your videos</h2>
            {listed.length === 0 && ready && <p className="muted">Videos you upload appear here.</p>}
            <ul>
              {listed.map((u) => {
                const current = u.upload_id === chosen?.upload_id;
                return (
                  <li key={u.upload_id} className={current ? 'current' : ''}>
                    <a className="cover" href={`#/${videoPath(u.upload_id)}`} aria-label={`Open ${u.location}, ${u.file_name}`} aria-current={current ? 'true' : undefined} />
                    <div>
                      <b title={u.file_name}>{u.location}</b>
                      <VideoState upload={u} found={incidents.filter((i) => i.upload_id === u.upload_id)} />
                    </div>
                    {!isRunning(u) && (
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Hide ${u.file_name} from this list`}
                        title="Hide from this list"
                        onClick={() => {
                          onHide(u.upload_id);
                          if (id === u.upload_id) go('video');
                          toast('Hidden from this list. The video and its incident stay.');
                        }}
                      >
                        <Icon name="close" size={17} />
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
            <p className="muted">Videos are deleted after 30 days.</p>
          </section>
        </aside>
      </div>
    </main>
  );
}

function Progress({ percent }: { percent: number }) {
  return (
    <div className="progress">
      <i style={{ width: `${percent}%` }} />
    </div>
  );
}

function VideoState({ upload: u, found }: { upload: VideoUploadItem; found: IncidentItem[] }) {
  return (
    <div className="video-state">
      {u.status === 'UPLOADED' && <span>Waiting its turn</span>}
      {u.status === 'PROCESSING' && (
        <>
          <Progress percent={u.progress_percent} />
          <span>{u.progress_percent}% checked</span>
        </>
      )}
      {u.status === 'FAILED' && <span className="failed">{u.failure_reason || 'The check failed'}</span>}
      {found.map((i) => (
        <span key={i.incident_id} className={i.event_type.toLowerCase()}>
          {i.review_note && inReview(i) ? 'Possible violence' : NAME[i.event_type]}
        </span>
      ))}
      {u.crowded && <span className="crowd">Crowded</span>}
      {u.status === 'DONE' && found.length === 0 && !u.crowded && <span>Nothing found</span>}
    </div>
  );
}

function UploadForm({ uploader: up }: { uploader: Uploader }) {
  const [over, setOver] = useState(false);
  const [missing, setMissing] = useState('');
  const place = useRef<HTMLInputElement | null>(null);
  const busy = Boolean(up.progress);
  const add = (list: FileList | null) => {
    const added = Array.from(list ?? []); // copied now: the browser empties the list when the input is cleared
    up.setFiles((old) => [...old, ...added]);
    setMissing('');
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!up.files.length) return setMissing('Choose a video first.');
    if (!up.place.trim()) {
      setMissing('Choose or write where it was filmed. The alert needs a place.');
      return place.current?.focus();
    }
    setMissing('');
    up.upload();
  };
  return (
    <form className={`upload${up.files.length > 1 ? ' many' : ''}`} onSubmit={submit}>
      <h2>Check a new video</h2>
      {up.files.map((f, k) => (
        <div key={`${f.name} ${k}`} className="picked">
          <Icon name="video" size={22} />
          <b>{f.name}</b>
          <button type="button" className="icon-button" disabled={busy} aria-label={`Remove ${f.name}`} onClick={() => up.setFiles((old) => old.filter((_, n) => n !== k))}>
            <Icon name="close" size={18} />
          </button>
        </div>
      ))}
      {!busy && (
        <label
          className={`drop${up.files.length ? ' small' : ''}${over ? ' over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            add(e.dataTransfer.files);
          }}
        >
          <b>{up.files.length ? 'Add more videos' : 'Choose videos'}</b>
          {!up.files.length && <span>MP4, AVI, MOV or MKV, up to 500 MB and 10 minutes</span>}
          <input
            type="file"
            multiple
            accept=".mp4,.avi,.mov,.mkv"
            onChange={(e) => {
              add(e.target.files);
              e.target.value = ''; // the same file can be chosen again
            }}
          />
        </label>
      )}
      {!busy && (
        <PlacePicker
          title="Where was it filmed?"
          value={up.place}
          onPick={(text) => {
            up.setPlace(text);
            setMissing('');
          }}
        />
      )}
      <label className="field">
        <span>Place, or type it yourself</span>
        <input
          ref={place}
          value={up.place}
          maxLength={200}
          disabled={busy}
          onChange={(e) => {
            up.setPlace(e.target.value);
            setMissing('');
          }}
          placeholder="For example: Library, first floor" />
      </label>
      <ErrorNote>{missing || up.error}</ErrorNote>
      <button className="button primary" disabled={busy}>
        {busy ? 'Uploading' : up.files.length > 1 ? `Upload and check ${up.files.length} videos` : 'Upload and check'}
      </button>
      {busy && (
        <p className="muted" role="status">
          {up.progress}
        </p>
      )}
    </form>
  );
}
