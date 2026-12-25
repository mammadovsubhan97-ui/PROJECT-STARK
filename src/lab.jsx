import '@vitejs/plugin-react/preamble'
import React from 'react'
import ReactDOM from 'react-dom/client'
import LabDisplay from './workstation/LabDisplay.jsx'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode>
        <LabDisplay />
    </React.StrictMode>,
)
