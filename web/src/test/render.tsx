import { render } from '@testing-library/react';
import { App, makeQueryClient } from '../App';

export function renderApp(path: string) {
  const client = makeQueryClient(() => undefined);
  client.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } });
  return { client, ...render(<App initialPath={path} queryClient={client} />) };
}
