import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import './App.css'

/* ─── pywebview bridge ─────────────────────────────────────────── */
const api = {
  async call(method, ...args) {
    if (window.pywebview?.api) return await window.pywebview.api[method](...args)
    console.warn(`pywebview not ready: ${method}`)
    return null
  }
}

/* ═══════════════════════════════════════════════════════════════ */
/*  ANIMATED BACKGROUND — floating orbs with blur                 */
/* ═══════════════════════════════════════════════════════════════ */
function AnimatedBg({ running, connected }) {
  const color = connected ? '#6edca0' : running ? '#f0d070' : '#6c8cff'
  return (
    <div className="animated-bg">
      <div className="orb orb-1" style={{ background: color }} />
      <div className="orb orb-2" style={{ background: color }} />
      <div className="orb orb-3" />
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  CONNECTION VISUALIZER — animated data flow between PCs        */
/* ═══════════════════════════════════════════════════════════════ */
function ConnectionViz({ edge, active, connected, controlLocal }) {
  const canvasRef = useRef(null)
  const animRef = useRef(null)
  const timeRef = useRef(0)

  const draw = useCallback(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    const rect = canvas.getBoundingClientRect()
    canvas.width = rect.width * dpr
    canvas.height = rect.height * dpr
    const ctx = canvas.getContext('2d')
    ctx.scale(dpr, dpr)
    const W = rect.width, H = rect.height
    ctx.clearRect(0, 0, W, H)

    const isHoriz = edge === 'left' || edge === 'right'
    const cx = W / 2, cy = H / 2

    // Monitor dimensions
    const mw = isHoriz ? 110 : 100
    const mh = isHoriz ? 72 : 66
    const gap = isHoriz ? 60 : 50

    let thisX, thisY, otherX, otherY
    if (isHoriz) {
      thisX = cx - mw - gap / 2; otherX = cx + gap / 2
      thisY = otherY = cy - mh / 2
      if (edge === 'left') [thisX, otherX] = [otherX, thisX]
    } else {
      thisX = otherX = cx - mw / 2
      thisY = cy - mh - gap / 2; otherY = cy + gap / 2
      if (edge === 'top') [thisY, otherY] = [otherY, thisY]
    }

    // Draw connection line
    if (active) {
      const t = timeRef.current
      let x1, y1, x2, y2
      if (isHoriz) {
        const leftX = Math.min(thisX, otherX)
        const rightX = Math.max(thisX, otherX)
        x1 = leftX + mw + 6; x2 = rightX - 6
        y1 = y2 = cy
      } else {
        const topY = Math.min(thisY, otherY)
        const bottomY = Math.max(thisY, otherY)
        x1 = x2 = cx
        y1 = topY + mh + 6; y2 = bottomY - 6
      }

      // Glow line
      ctx.save()
      ctx.strokeStyle = connected ? 'rgba(110,220,160,0.15)' : 'rgba(108,140,255,0.1)'
      ctx.lineWidth = 12
      ctx.lineCap = 'round'
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke()

      // Main line
      ctx.strokeStyle = connected ? 'rgba(110,220,160,0.5)' : 'rgba(108,140,255,0.3)'
      ctx.lineWidth = 2
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke()

      // Animated dots flowing along the line
      if (connected) {
        for (let i = 0; i < 5; i++) {
          const progress = ((t * 0.8 + i * 0.2) % 1)
          const px = x1 + (x2 - x1) * progress
          const py = y1 + (y2 - y1) * progress
          const alpha = Math.sin(progress * Math.PI) * 0.9
          const sz = 2 + Math.sin(progress * Math.PI) * 2

          ctx.fillStyle = `rgba(110,220,160,${alpha})`
          ctx.shadowColor = '#6edca0'
          ctx.shadowBlur = 8
          ctx.beginPath(); ctx.arc(px, py, sz, 0, Math.PI * 2); ctx.fill()
        }
      }
      ctx.restore()
    }

    // Draw monitors
    const drawMonitor = (x, y, w, h, label, isActive, accent) => {
      ctx.save()

      // Outer glow when active
      if (isActive) {
        ctx.shadowColor = accent
        ctx.shadowBlur = 20
        ctx.fillStyle = accent
        ctx.globalAlpha = 0.1
        ctx.beginPath()
        ctx.roundRect(x - 2, y - 2, w + 4, h + 4, 6)
        ctx.fill()
        ctx.globalAlpha = 1
        ctx.shadowBlur = 0
      }

      // Bezel
      ctx.fillStyle = isActive ? '#2a2a44' : '#1a1a2e'
      ctx.strokeStyle = isActive ? accent : '#2a2a3d'
      ctx.lineWidth = isActive ? 1.5 : 1
      ctx.beginPath()
      ctx.roundRect(x - 2, y - 2, w + 4, h + 4, 6)
      ctx.fill(); ctx.stroke()

      // Screen
      const grad = ctx.createLinearGradient(x, y, x, y + h)
      if (isActive) {
        grad.addColorStop(0, '#181830')
        grad.addColorStop(1, '#0e0e1e')
      } else {
        grad.addColorStop(0, '#141424')
        grad.addColorStop(1, '#0c0c1a')
      }
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.roundRect(x, y, w, h, 4)
      ctx.fill()

      // Screen content — activity indicator
      if (isActive) {
        ctx.globalAlpha = 0.15
        ctx.fillStyle = accent
        const barH = 3
        for (let i = 0; i < 4; i++) {
          const bw = 20 + Math.sin(timeRef.current * 2 + i) * 15
          ctx.beginPath()
          ctx.roundRect(x + 10, y + 14 + i * 10, bw, barH, 2)
          ctx.fill()
        }
        ctx.globalAlpha = 1
      }

      // Label
      ctx.font = `600 9px 'Segoe UI', sans-serif`
      ctx.textAlign = 'center'
      ctx.fillStyle = isActive ? '#ccc' : '#555'
      ctx.fillText(label, x + w / 2, y + h - 8)

      // Stand
      ctx.fillStyle = '#222238'
      ctx.fillRect(x + w / 2 - 10, y + h + 2, 20, 4)
      ctx.fillRect(x + w / 2 - 16, y + h + 6, 32, 3)

      ctx.restore()
    }

    const thisActive = active && controlLocal
    const otherActive = active && !controlLocal
    drawMonitor(thisX, thisY, mw, mh, 'THIS PC', thisActive, '#6edca0')
    drawMonitor(otherX, otherY, mw, mh, 'OTHER PC', otherActive, '#6c8cff')
  }, [edge, active, connected, controlLocal])

  useEffect(() => {
    const tick = () => {
      timeRef.current += 0.008
      draw()
      animRef.current = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(animRef.current)
  }, [draw])

  return (
    <div className="conn-viz">
      <canvas ref={canvasRef} />
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  SEGMENTED CONTROL — iOS-style toggle                          */
/* ═══════════════════════════════════════════════════════════════ */
function SegmentedControl({ options, value, onChange, disabled }) {
  const idx = options.findIndex(o => o.value === value)
  return (
    <div className={`segmented ${disabled ? 'disabled' : ''}`}>
      <div className="seg-track">
        <div className="seg-thumb" style={{ left: `${idx * (100 / options.length)}%`, width: `${100 / options.length}%` }} />
        {options.map(o => (
          <button
            key={o.value}
            className={`seg-btn ${value === o.value ? 'active' : ''}`}
            onClick={() => !disabled && onChange(o.value)}
            disabled={disabled}
          >
            <span className="seg-icon">{o.icon}</span>
            <span>{o.label}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  EDGE SELECTOR — visual grid with animated selection           */
/* ═══════════════════════════════════════════════════════════════ */
function EdgeSelector({ value, onChange, disabled }) {
  const positions = {
    top:    { gridRow: 1, gridColumn: 2 },
    left:   { gridRow: 2, gridColumn: 1 },
    right:  { gridRow: 2, gridColumn: 3 },
    bottom: { gridRow: 3, gridColumn: 2 },
  }
  const arrows = { top: '↑', left: '←', right: '→', bottom: '↓' }

  return (
    <div className="edge-grid">
      {Object.entries(positions).map(([dir, pos]) => (
        <button
          key={dir}
          className={`edge-cell ${value === dir ? 'active' : ''}`}
          style={pos}
          onClick={() => !disabled && onChange(dir)}
          disabled={disabled}
        >
          <span className="edge-arrow">{arrows[dir]}</span>
          <span className="edge-name">{dir}</span>
        </button>
      ))}
      <div className="edge-center" style={{ gridRow: 2, gridColumn: 2 }}>
        <svg width="28" height="20" viewBox="0 0 28 20" fill="none">
          <rect x="1" y="1" width="26" height="16" rx="2" stroke="currentColor" strokeWidth="1.5" />
          <rect x="10" y="17" width="8" height="2" rx="1" fill="currentColor" />
        </svg>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  TOGGLE SWITCH — custom checkbox                               */
/* ═══════════════════════════════════════════════════════════════ */
function Toggle({ checked, onChange, label }) {
  return (
    <label className="toggle-row">
      <div className={`toggle ${checked ? 'on' : 'off'}`} onClick={() => onChange(!checked)}>
        <div className="toggle-knob" />
      </div>
      <span>{label}</span>
    </label>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  STATUS BADGE — animated status indicator                      */
/* ═══════════════════════════════════════════════════════════════ */
function StatusBadge({ running, connected, text }) {
  const variant = connected ? 'connected' : running ? 'active' : 'idle'
  return (
    <div className={`status-badge ${variant}`}>
      <div className="status-ring">
        <div className="status-dot" />
      </div>
      <span>{text}</span>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  MAIN APP                                                      */
/* ═══════════════════════════════════════════════════════════════ */
const ts = () => new Date().toLocaleTimeString('en-GB', { hour12: false })

function App() {
  const [localIp, setLocalIp] = useState('...')
  const [role, setRole] = useState('server')
  const [edge, setEdge] = useState('right')
  const [port, setPort] = useState('24800')
  const [serverIp, setServerIp] = useState('192.168.1.')
  const [running, setRunning] = useState(false)
  const [connected, setConnected] = useState(false)
  const [controlLocal, setControlLocal] = useState(true)
  const [statusText, setStatusText] = useState('Idle')
  const [controlMsg, setControlMsg] = useState('')
  const [logs, setLogs] = useState([])
  const [installState, setInstallState] = useState(null)
  const [installing, setInstalling] = useState(false)
  const [optDesktop, setOptDesktop] = useState(true)
  const [optStartup, setOptStartup] = useState(true)
  const [optFirewall, setOptFirewall] = useState(true)
  const [showSettings, setShowSettings] = useState(false)
  const logEndRef = useRef(null)

  const addLog = useCallback((msg, level = 'info') => {
    setLogs(prev => {
      const next = [...prev, { time: ts(), msg, level }]
      return next.length > 80 ? next.slice(-80) : next
    })
  }, [])

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [logs])

  // Init
  useEffect(() => {
    const init = async () => {
      let tries = 0
      while (!window.pywebview?.api && tries < 50) {
        await new Promise(r => setTimeout(r, 100))
        tries++
      }
      if (!window.pywebview?.api) {
        addLog('Bridge not available', 'error')
        return
      }
      const ip = await api.call('get_local_ip')
      if (ip) setLocalIp(ip)
      addLog('Ready', 'success')
      if (ip) addLog(`Network: ${ip}`, 'info')
      refreshInstall()
    }
    init()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Poll state
  useEffect(() => {
    const poll = setInterval(async () => {
      if (!window.pywebview?.api) return
      const s = await api.call('get_state')
      if (!s) return

      if (s.connected !== connected) {
        setConnected(s.connected)
        if (s.connected) {
          addLog('Peer connected', 'success')
          setStatusText('Connected')
        } else if (running) {
          addLog('Peer disconnected', 'error')
          setStatusText('Waiting…')
        }
      }
      if (s.control_local !== controlLocal) {
        setControlLocal(s.control_local)
        if (s.control_local) {
          setControlMsg('Control: This PC')
          addLog('Control → This PC', 'success')
        } else {
          setControlMsg('Control: Remote PC')
          addLog('Control → Remote PC', 'info')
        }
      }
    }, 250)
    return () => clearInterval(poll)
  }, [running, connected, controlLocal, addLog])

  const refreshInstall = async () => {
    const s = await api.call('get_install_state')
    setInstallState(s)
  }

  // Handlers
  const handleStart = async () => {
    if (running) {
      await api.call('stop')
      setRunning(false); setConnected(false); setControlLocal(true)
      setStatusText('Idle'); setControlMsg('')
      addLog('Stopped', 'info')
      return
    }
    const portNum = parseInt(port)
    if (isNaN(portNum) || portNum < 1 || portNum > 65535) {
      addLog('Invalid port', 'error'); return
    }
    if (role === 'client' && !serverIp.trim()) {
      addLog('Enter server IP', 'error'); return
    }
    const res = await api.call('start', role, edge, serverIp.trim(), portNum)
    if (res?.ok) {
      setRunning(true)
      setStatusText(role === 'server' ? 'Waiting…' : 'Connecting…')
      addLog(role === 'server' ? `Listening on :${portNum}` : `Connecting to ${serverIp}:${portNum}`, 'success')
    } else {
      addLog(`Failed: ${res?.error || 'Unknown'}`, 'error')
    }
  }

  const handleInstall = async () => {
    setInstalling(true); addLog('Installing…', 'info')
    const res = await api.call('install', optDesktop, optStartup, optFirewall)
    setInstalling(false)
    addLog(res?.ok ? `✓ ${res.msg}` : `✗ ${res?.msg || 'Failed'}`, res?.ok ? 'success' : 'error')
    refreshInstall()
  }

  const handleUninstall = async () => {
    addLog('Uninstalling…', 'info')
    const res = await api.call('uninstall')
    addLog(res?.ok ? `✓ ${res.msg}` : `✗ ${res?.msg || 'Failed'}`, res?.ok ? 'success' : 'error')
    refreshInstall()
  }

  const handleOpenInstalled = async () => {
    await api.call('open_installed')
    addLog('Launched installed copy', 'success')
  }

  const roleOptions = useMemo(() => [
    { value: 'server', label: 'Server', icon: '⌨' },
    { value: 'client', label: 'Client', icon: '🖥' },
  ], [])

  // ─── Render ────────────────────────────────────────────────
  return (
    <div className="app">
      <AnimatedBg running={running} connected={connected} />

      {/* ── Left Panel ─────────────────────────────────────── */}
      <aside className="sidebar">
        {/* Brand */}
        <div className="brand">
          <div className="brand-icon">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="2" y="3" width="20" height="14" rx="2" />
              <path d="M8 21h8M12 17v4" />
            </svg>
          </div>
          <div>
            <h1>Sharby</h1>
            <span className="brand-sub">Share • Control • Connect</span>
          </div>
        </div>

        {/* Network info */}
        <div className="net-card glass">
          <div className="net-label">YOUR IP</div>
          <div className="net-ip">{localIp}</div>
          <div className="net-port">Port {port}</div>
        </div>

        {/* Status */}
        <StatusBadge running={running} connected={connected} text={statusText} />
        {controlMsg && (
          <div className={`control-tag ${controlLocal ? 'local' : 'remote'}`}>{controlMsg}</div>
        )}

        {/* Nav actions */}
        <div className="sidebar-spacer" />
        <button className="nav-btn" onClick={() => setShowSettings(!showSettings)}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>
          </svg>
          <span>Setup</span>
        </button>
        <div className="sidebar-footer">
          <kbd>Scroll Lock</kbd>
          <span>Toggle control</span>
        </div>
      </aside>

      {/* ── Main Content ───────────────────────────────────── */}
      <main className="main">
        {/* Connection Viz */}
        <div className="viz-panel glass">
          <ConnectionViz edge={edge} active={running} connected={connected} controlLocal={controlLocal} />
          {!running && <div className="viz-hint">Configure and press Start</div>}
          {running && connected && <div className="viz-connected">Link Active</div>}
        </div>

        {/* Config area */}
        <div className="config-grid">
          {/* Role */}
          <section className="config-section glass">
            <h3>Role</h3>
            <SegmentedControl options={roleOptions} value={role} onChange={r => { setRole(r); addLog(`Role → ${r}`) }} disabled={running} />
            <p className="hint">
              {role === 'server'
                ? 'This PC has the physical keyboard & mouse'
                : 'This PC receives input from the server'}
            </p>
          </section>

          {/* Edge */}
          <section className="config-section glass">
            <h3>Layout</h3>
            <EdgeSelector value={edge} onChange={e => { setEdge(e); addLog(`Edge → ${e}`) }} disabled={running} />
            <p className="hint">Where the other monitor sits relative to this one</p>
          </section>

          {/* Client IP input */}
          {role === 'client' && (
            <section className="config-section glass client-ip-section">
              <h3>Server Address</h3>
              <div className="ip-input-wrap">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>
                </svg>
                <input
                  className="ip-input"
                  value={serverIp}
                  onChange={e => setServerIp(e.target.value)}
                  placeholder="192.168.1.x"
                  disabled={running}
                />
              </div>
              <p className="hint">Enter the IP shown on the server PC</p>
            </section>
          )}

          {/* Port */}
          <section className="config-section glass port-section">
            <h3>Port</h3>
            <input className="port-input" value={port} onChange={e => setPort(e.target.value)} disabled={running} />
          </section>
        </div>

        {/* Start / Stop */}
        <button className={`action-btn ${running ? 'stop' : 'go'}`} onClick={handleStart}>
          {running ? (
            <>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2" /></svg>
              Stop Sharby
            </>
          ) : (
            <>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><polygon points="6,4 20,12 6,20" /></svg>
              Start Sharby
            </>
          )}
        </button>

        {/* Activity Log */}
        <div className="log-panel glass">
          <div className="log-header">
            <h3>Activity</h3>
            <span className="log-count">{logs.length}</span>
          </div>
          <div className="log-scroll">
            {logs.length === 0 && <div className="log-empty">No activity yet</div>}
            {logs.map((e, i) => (
              <div key={i} className={`log-line ${e.level}`}>
                <span className="log-ts">{e.time}</span>
                <span className="log-dot" />
                <span className="log-text">{e.msg}</span>
              </div>
            ))}
            <div ref={logEndRef} />
          </div>
        </div>
      </main>

      {/* ── Settings Drawer ────────────────────────────────── */}
      <div className={`drawer-overlay ${showSettings ? 'open' : ''}`} onClick={() => setShowSettings(false)} />
      <aside className={`drawer ${showSettings ? 'open' : ''}`}>
        <div className="drawer-head">
          <h2>Setup</h2>
          <button className="drawer-close" onClick={() => setShowSettings(false)}>✕</button>
        </div>
        <div className="drawer-body">
          <InstallPanel
            state={installState}
            installing={installing}
            optDesktop={optDesktop} setOptDesktop={setOptDesktop}
            optStartup={optStartup} setOptStartup={setOptStartup}
            optFirewall={optFirewall} setOptFirewall={setOptFirewall}
            onInstall={handleInstall}
            onUninstall={handleUninstall}
            onOpenInstalled={handleOpenInstalled}
          />
        </div>
      </aside>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════ */
/*  INSTALL PANEL                                                 */
/* ═══════════════════════════════════════════════════════════════ */
function InstallPanel({
  state, installing,
  optDesktop, setOptDesktop, optStartup, setOptStartup,
  optFirewall, setOptFirewall,
  onInstall, onUninstall, onOpenInstalled
}) {
  if (!state) return <div className="drawer-placeholder">Loading…</div>

  if (!state.frozen) {
    return (
      <div className="drawer-info">
        <div className="drawer-info-icon">🛠</div>
        <p>Development Mode</p>
        <span>Install options are available in the built .exe</span>
      </div>
    )
  }

  if (state.installed && state.from_install) {
    return (
      <div className="install-done">
        <div className="install-check">✓</div>
        <p>Sharby is installed</p>
        <span className="install-path">{state.install_dir}</span>
        <button className="btn-danger" onClick={onUninstall}>Uninstall</button>
      </div>
    )
  }

  if (state.installed) {
    return (
      <div className="install-done">
        <div className="install-check warn">⚠</div>
        <p>Installed (running portable)</p>
        <div className="install-actions">
          <button className="btn-primary" onClick={onOpenInstalled}>Open Installed</button>
          <button className="btn-danger" onClick={onUninstall}>Uninstall</button>
        </div>
      </div>
    )
  }

  return (
    <div className="install-form">
      <p className="install-desc">Install for shortcuts, auto-start, and firewall rules</p>
      <div className="toggle-group">
        <Toggle checked={optDesktop} onChange={setOptDesktop} label="Desktop shortcut" />
        <Toggle checked={optStartup} onChange={setOptStartup} label="Start with Windows" />
        <Toggle checked={optFirewall} onChange={setOptFirewall} label="Firewall exception" />
      </div>
      <button className="btn-primary full" onClick={onInstall} disabled={installing}>
        {installing ? 'Installing…' : 'Install Sharby'}
      </button>
    </div>
  )
}

export default App
