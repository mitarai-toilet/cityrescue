import { useEffect, useState } from 'react';
import { ApiError } from './api';

type ResourceState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; error: unknown };

export function useCampusResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<ResourceState<T>>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal).then((data) => {
      if (!controller.signal.aborted) setState({ status: 'ready', data });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setState({ status: 'error', error });
    });
    return () => controller.abort();
  }, [load, attempt]);

  function retry() {
    setState({ status: 'loading' });
    setAttempt((previous) => previous + 1);
  }

  return { ...state, retry };
}

export function CampusResourceStatus({ resource, label, retryLabel }: {
  resource: ResourceState<unknown> & { retry: () => void };
  label: string;
  retryLabel: string;
}) {
  if (resource.status === 'ready') return null;
  if (resource.status === 'loading') return <p className="muted" role="status">正在加载{label}…</p>;

  const error = resource.error;
  const missing = error instanceof ApiError &&
    (error.detail as { code?: string } | null)?.code === 'data_file_missing';
  return <>
    <p className="feedback error" role="alert">
      {missing ? `当前校区缺少${label}所需的数据。` : `${label}加载失败，请重试。`}
    </p>
    <button type="button" className="link-button" onClick={resource.retry}>{retryLabel}</button>
  </>;
}
