import { useEffect, useRef, type ReactNode } from 'react';
import { silence, useAlarm, useSoundState, type Alarm } from '../lib/alarm';
import { becameFire, dangerName, isLate, NAME, REVIEW_SECONDS } from '../lib/rules';
import { duration, since, useNow } from '../lib/time';
import type { IncidentItem } from '../types';
import { Footage } from './Footage';
import type { RunningCamera } from './LiveMirror';

interface WindowProps {
  /** Its color: fire, smoke, violence, or clinic. Urgent is always red, like fire. */
  tone: string;
  title: string;
  clock?: string;
  picture?: ReactNode;
  place: string;
  children: ReactNode;
  button: string;
  onOpen: () => void;
  alarm: Alarm;
  /** What it rings for. The same in every tab. */
  alarmId: string;
}

/** A window over the page that cannot be put away: the only way on is its button. It rings until then. */
export function WarningWindow({ alarm, alarmId, tone, title, clock, picture, place, children, button, onOpen }: WindowProps) {
  const dialog = useRef<HTMLDialogElement | null>(null);
  const show = () => {
    const element = dialog.current;
    if (element?.isConnected && !element.open) element.showModal();
  };
  useEffect(show, []);
  useAlarm(alarm, alarmId);
  const sound = useSoundState();

  return (
    <dialog
      ref={dialog}
      className={`warning-window ${tone}`}
      role="alertdialog"
      aria-labelledby="warning-title"
      aria-describedby="warning-text"
      onCancel={(e) => e.preventDefault()}
      // A second press of Escape closes a window in Chrome even so. It opens again.
      onClose={show}
    >
      <header>
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path
            fillRule="evenodd"
            d="M10.3 3.2a2 2 0 0 1 3.4 0l8.7 14.9A2 2 0 0 1 20.7 21H3.3a2 2 0 0 1-1.7-2.9ZM11 9v5.5h2V9Zm0 7v2h2v-2Z"
          />
        </svg>
        <h2 id="warning-title">{title}</h2>
        {clock && <time>{clock}</time>}
      </header>
      <div className={`what${picture ? '' : ' no-image'}`}>
        {picture}
        <div>
          <p className="place">{place}</p>
          <div id="warning-text">{children}</div>
        </div>
      </div>
      <footer>
        {sound === 'blocked' && <p>Click anywhere to hear the alarm</p>}
        <button
          type="button"
          onClick={() => {
            silence(alarmId);
            onOpen();
          }}
          autoFocus
        >
          {button}
        </button>
      </footer>
    </dialog>
  );
}

/** Opens for every new danger, again every minute when nobody decides in time, and when smoke became fire. */
export function DangerWindow({
  incident: i,
  live,
  hasVideo,
  more,
  onOpen,
}: {
  incident: IncidentItem;
  /** The camera of this incident, when it is running */
  live: RunningCamera | null;
  hasVideo: boolean;
  more: number;
  onOpen: () => void;
}) {
  const now = useNow();
  const fire = becameFire(i);
  const late = isLate(i);
  const passed = since(i.detected_at, now);
  const minutes = Math.floor(passed / 60_000);
  const text = fire
    ? 'The campus was told about smoke. Tell them it is a fire.'
    : late
      ? `Nobody has decided for over ${minutes > 1 ? `${minutes} minutes` : 'a minute'}. The campus does not know yet.`
      : {
          FIRE: 'Review it before the time runs out.',
          SMOKE: 'Smoke can become a fire. Review it before the time runs out.',
          VIOLENCE: `${i.review_note ? 'The model is not sure. ' : ''}Watch the video before you decide.`,
        }[i.event_type];

  return (
    <WarningWindow
      alarm="security"
      alarmId={`${i.incident_id} ${i.priority} ${i.event_type}`}
      tone={fire || late ? 'fire' : i.event_type.toLowerCase()}
      title={fire ? 'Smoke became fire' : late ? `Urgent ${NAME[i.event_type].toLowerCase()}` : `${dangerName(i)} detected`}
      clock={fire ? undefined : duration(late ? passed : Math.max(0, REVIEW_SECONDS * 1000 - passed))}
      picture={<Footage incident={i} live={live} hasVideo={hasVideo} />}
      place={i.location}
      button={fire ? 'Update the alert' : 'Review now'}
      onOpen={onOpen}
    >
      <p>{text}</p>
      {fire && !live && !hasVideo && <p className="picture-note">The picture is the smoke you confirmed.</p>}
      {more > 0 && <p className="more">{more} more waiting for review</p>}
    </WarningWindow>
  );
}
