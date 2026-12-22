// One entry point; load only the collection workspace currently being used.
import { $, api } from './shell.js';
import { initLayout, paintState, pollState } from './workspace.js';

async function boot() {
  initLayout('collect');
  const page = document.body.dataset.collectionPage;
  if (page === 'runs') {
    await import('./app.js');
    return;
  }
  if (page === 'history') {
    await import('./history.js');
    return;
  }
  const feature = await import('./collect-config.js');
  const state = await api('/api/state');
  paintState(state);
  const update = feature.initConfig(state);
  await (page === 'sources' ? feature.loadSources() : feature.loadKeywords());
  pollState(update);
}
boot().catch((error) => {
  const message = $('connection-error');
  message.textContent = 'Chưa mở được chức năng thu thập. ' + error.message;
  message.hidden = false;
});
