import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def main() -> None:
    parser = argparse.ArgumentParser(description='Generate synthetic camera status and events data.')
    parser.add_argument('--cameras', type=int, default=12)
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--status-file', default='data/camera_status.json')
    parser.add_argument('--events-file', default='data/camera_events.json')
    args = parser.parse_args()

    random.seed(args.seed)
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=args.days)

    statuses: dict[str, dict] = {}
    events: list[dict] = []

    for i in range(1, args.cameras + 1):
        cam_id = f'cam-{i:03d}'
        ip = f'192.0.2.{i}'

        current_status = 'O' if random.random() > 0.35 else 'F'
        current_reason = 'ok' if current_status == 'O' else random.choice(['tcp', 'rtsp'])

        change_time = start + timedelta(hours=random.randint(2, 24))
        event_count = random.randint(6, 22)

        for _ in range(event_count):
            if random.random() > 0.55:
                current_status = 'F' if current_status == 'O' else 'O'
            current_reason = 'ok' if current_status == 'O' else random.choice(['tcp', 'rtsp'])
            events.append(
                {
                    'id': cam_id,
                    'status': current_status,
                    'reason': current_reason,
                    'ts_utc': iso(change_time),
                }
            )
            change_time += timedelta(hours=random.randint(2, 12), minutes=random.randint(0, 59))
            if change_time > now:
                break

        last_check = now - timedelta(minutes=random.randint(0, 20))
        last_change = min(change_time, now) - timedelta(minutes=random.randint(5, 90))

        statuses[cam_id] = {
            'id': cam_id,
            'ip': ip,
            'status': current_status,
            'reason': current_reason,
            'last_check_utc': iso(last_check),
            'last_change_utc': iso(last_change),
        }

    events.sort(key=lambda e: e['ts_utc'])

    status_path = Path(args.status_file)
    events_path = Path(args.events_file)
    status_path.parent.mkdir(parents=True, exist_ok=True)
    events_path.parent.mkdir(parents=True, exist_ok=True)

    status_path.write_text(json.dumps(statuses, ensure_ascii=True, indent=2), encoding='utf-8')
    events_path.write_text(json.dumps(events, ensure_ascii=True, indent=2), encoding='utf-8')

    online = sum(1 for s in statuses.values() if s['status'] == 'O')
    offline = sum(1 for s in statuses.values() if s['status'] == 'F')
    print(f'Generated {len(statuses)} cameras')
    print(f'Online: {online} | Offline: {offline}')
    print(f'Events: {len(events)}')
    print(f'Status file: {status_path}')
    print(f'Events file: {events_path}')


if __name__ == '__main__':
    main()

