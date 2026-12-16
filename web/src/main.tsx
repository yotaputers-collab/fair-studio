import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import PlatformApp from './PlatformApp';
import './styles.css';

// /admin is the separate organisation manager for the platform owner, outside every organisation.
const path = window.location.pathname;
const isPlatform = path === '/admin' || path.startsWith('/admin/');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isPlatform ? <PlatformApp /> : <App />}
  </StrictMode>,
);
