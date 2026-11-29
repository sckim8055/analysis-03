import { render } from '@testing-library/react';
import { App, makeQueryClient } from '../App';
import type { WorkspaceState } from '../lib/workspace';
import { saveWorkspace } from '../lib/workspace';

export function renderApp(path: string) {
  const client = makeQueryClient(() => undefined);
  client.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } });
  return { client, ...render(<App initialPath={path} queryClient={client} />) };
}

export function seedWorkspace(projectId: string, ws: Partial<WorkspaceState>) {
  saveWorkspace(projectId, { marks: {}, ...ws });
}
