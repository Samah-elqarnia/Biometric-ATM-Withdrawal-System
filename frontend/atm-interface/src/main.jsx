import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import { AtmSessionProvider } from './context/AtmSession.jsx';
import './styles.css';

// base Vite : "/atm/" en production, "/" en developpement.
const basename = import.meta.env.BASE_URL.replace(/\/$/, '');

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter basename={basename}>
      <AtmSessionProvider>
        <App />
      </AtmSessionProvider>
    </BrowserRouter>
  </StrictMode>,
);
