import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <BrowserRouter>
    {document.documentElement.classList.contains('test') && <div className="testbar">
      <b>Test version:</b> enter made-up information only. <span lang="hi"><b>परीक्षण:</b> केवल काल्पनिक जानकारी भरें।</span></div>}
    <App />
  </BrowserRouter>,
)
