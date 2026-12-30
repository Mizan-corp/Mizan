// The standalone studio entry (studio.html). It renders the native editor; the older
// React inspector that used to live here was deleted once the native editor replaced it,
// so every shipped entry now serves one editor. `?editor=tree` is still accepted (the
// studio harness passes it) and needs no handling: the native editor is the only one left.
import { createRoot } from 'react-dom/client';
import { wearAppLook } from './appLook';
import './studio.css';
import NativeStudio from './NativeStudio';

// Hosted builds talk to the deployment's own system API with the signed-in workspace
// session; the local-only loopback bridge is the default for a developer's own machine.
const API_BASE: string = import.meta.env.VITE_STUDIO_API ?? '/__studio/api';

wearAppLook();
createRoot(document.getElementById('root')!).render(<NativeStudio apiBase={API_BASE} />);
