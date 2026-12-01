import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import {connectSyntheticApi} from '../src/api/client';
import '../src/styles.css';
import '../src/styles/motion.css';

const root=createRoot(document.getElementById('root')!);
connectSyntheticApi().then(()=>import('../src/App')).then(({default:App})=>root.render(<StrictMode><App demo /></StrictMode>))
  .catch(()=>root.render(<main role="alert">Synthetic demo backend not connected. Start the offline demo launcher. No market data was requested.</main>));
