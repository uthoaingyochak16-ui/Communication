import { Link } from "react-router-dom";
import "./mobileLogin.css";

function InkWashArtwork() {
  return (
    <svg className="qf-ml-scene qf-ml-scene-half" viewBox="0 0 390 372" aria-hidden="true">
      <defs>
        <filter id="qf-ml-wash" x="-10%" y="-10%" width="120%" height="120%">
          <feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="7" result="noise" />
          <feDisplacementMap in="SourceGraphic" in2="noise" scale="22" />
        </filter>
        <filter id="qf-ml-soft" x="-10%" y="-10%" width="120%" height="120%">
          <feTurbulence type="fractalNoise" baseFrequency="0.06" numOctaves="2" seed="3" result="noise" />
          <feDisplacementMap in="SourceGraphic" in2="noise" scale="9" />
        </filter>
        <linearGradient id="qf-ml-reflection" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1F3E8F" stopOpacity="0.95" />
          <stop offset="0.7" stopColor="#2D52AC" stopOpacity="0.45" />
          <stop offset="1" stopColor="#2D52AC" stopOpacity="0" />
        </linearGradient>
      </defs>

      <g className="qf-ml-ink" filter="url(#qf-ml-wash)">
        <path d="M390 0 L262 0 C 252 24, 226 36, 234 64 C 240 88, 208 96, 202 122 C 194 150, 220 166, 212 192 C 206 214, 232 232, 248 252 L390 252 Z" fill="#1F3E8F" />
        <path className="qf-ml-bleed" d="M390 20 C 330 24, 300 50, 292 84 C 284 118, 250 120, 246 150 C 244 176, 270 190, 262 216 L390 216 Z" fill="#4A70C9" opacity=".45" />
        <path className="qf-ml-bleed qf-ml-bleed-slow" d="M390 120 C 360 126, 340 150, 346 180 C 350 210, 330 226, 322 252 L390 252 Z" fill="#14296B" opacity=".5" />
      </g>

      <g className="qf-ml-water" filter="url(#qf-ml-wash)">
        <path d="M390 252 L250 252 C 236 270, 214 280, 222 304 C 230 328, 204 342, 214 372 L390 372 Z" fill="url(#qf-ml-reflection)" />
      </g>
      <line x1="0" y1="252" x2="390" y2="252" stroke="#1F3E8F" strokeOpacity=".4" strokeWidth="1" />
      <g stroke="#EEEAE0" strokeWidth="1.6" strokeLinecap="round">
        <line className="qf-ml-shimmer" style={{ "--duration": "3.2s" }} x1="262" y1="262" x2="300" y2="262" />
        <line className="qf-ml-shimmer" style={{ "--duration": "4.1s" }} x1="300" y1="276" x2="352" y2="276" />
        <line className="qf-ml-shimmer" style={{ "--duration": "3.6s" }} x1="252" y1="290" x2="296" y2="290" />
        <line className="qf-ml-shimmer" style={{ "--duration": "4.8s" }} x1="316" y1="306" x2="366" y2="306" />
        <line className="qf-ml-shimmer" style={{ "--duration": "3.9s" }} x1="262" y1="322" x2="304" y2="322" />
        <line className="qf-ml-shimmer" style={{ "--duration": "5s" }} x1="326" y1="342" x2="372" y2="342" />
      </g>

      <g className="qf-ml-house">
        <rect x="204" y="250" width="148" height="4" fill="#20202E" />
        <rect x="226" y="184" width="28" height="66" fill="#E9E5DA" />
        <rect x="252" y="148" width="84" height="102" fill="#F8F5ED" />
        <polygon points="222,188 240,172 258,184 254,188 240,178 226,190" fill="#20202E" />
        <polygon points="246,152 294,126 342,154 336,158 294,134 252,158" fill="#20202E" />
        <rect x="262" y="166" width="8" height="11" fill="#20202E" />
        <rect x="318" y="166" width="8" height="11" fill="#20202E" />
        <rect x="318" y="196" width="10" height="13" fill="#20202E" />
        <rect x="234" y="204" width="6" height="9" fill="#20202E" />
        <path d="M280 250 V228 a11 11 0 0 1 22 0 V250 Z" fill="#20202E" />
      </g>

      <g className="qf-ml-tree">
        <path d="M334 252 C 332 236, 338 224, 344 212" fill="none" stroke="#3B2A2A" strokeWidth="3" strokeLinecap="round" />
        <g filter="url(#qf-ml-soft)" fill="#C4243C">
          <circle cx="346" cy="196" r="18" />
          <circle cx="366" cy="208" r="13" />
          <circle cx="330" cy="190" r="12" />
          <circle cx="358" cy="180" r="12" />
        </g>
        <g filter="url(#qf-ml-soft)" fill="#E2485E" opacity=".7">
          <circle cx="350" cy="192" r="8" />
          <circle cx="334" cy="194" r="6" />
        </g>
      </g>
      <ellipse className="qf-ml-petal" style={{ "--duration": "7s", "--delay": "-1s" }} cx="350" cy="206" rx="2.6" ry="1.6" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "9s", "--delay": "-5s" }} cx="364" cy="214" rx="2.2" ry="1.4" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "8s", "--delay": "-3s" }} cx="336" cy="204" rx="2.4" ry="1.5" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "10s", "--delay": "-7s" }} cx="356" cy="200" rx="2" ry="1.3" fill="#C4243C" />

      <g className="qf-ml-boat">
        <g transform="translate(32,243)">
          <g className="qf-ml-boat-bob">
            <path d="M0 0 L46 0 L38 9 L8 9 Z" fill="#4A2A25" />
            <path d="M12 0 L12 -15" stroke="#4A2A25" strokeWidth="1.6" strokeLinecap="round" />
            <path d="M12 -12 L30 -2 L12 -2 Z" fill="#B3243B" opacity=".9" />
          </g>
          <ellipse cx="23" cy="12" rx="30" ry="2.4" fill="#1F3E8F" opacity=".35" />
          <line x1="-8" y1="15" x2="54" y2="15" stroke="#1F3E8F" strokeOpacity=".35" strokeWidth="1" />
        </g>
      </g>
    </svg>
  );
}

/* Big phones (user's request): the SAME picture as on small phones — same house, tree, boat, same places, colours
   and animations. On a small phone the blue beside the house is half a cloud (cut flat at the picture's right edge);
   here it is one whole cloud: ragged on every side, about the same size, nothing extra. The water under it is closed
   the same way, and the boat's water line runs edge to edge. viewBox 440 wide so the cloud's right side fits.
   Own ids: the small picture is hidden with display:none there, and a filter inside a hidden <svg> stops working. */
const CLOUD = "M262 14 C 290 2, 330 0, 360 8 C 384 14, 404 10, 410 34 C 418 62, 398 84, 410 110 C 422 138, 398 160, 410 188 C 418 214, 398 232, 404 252 L248 252 C 232 232, 206 214, 212 192 C 220 166, 194 150, 202 122 C 208 96, 240 88, 234 64 C 226 36, 244 22, 262 14 Z";

function FullInkWashArtwork() {
  return (
    <svg className="qf-ml-scene qf-ml-scene-full" viewBox="0 0 440 372" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
      <defs>
        <filter id="qf-mlf-wash" x="-10%" y="-10%" width="120%" height="120%">
          <feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="7" result="noise" />
          <feDisplacementMap in="SourceGraphic" in2="noise" scale="22" />
        </filter>
        <filter id="qf-mlf-soft" x="-10%" y="-10%" width="120%" height="120%">
          <feTurbulence type="fractalNoise" baseFrequency="0.06" numOctaves="2" seed="3" result="noise" />
          <feDisplacementMap in="SourceGraphic" in2="noise" scale="9" />
        </filter>
        <linearGradient id="qf-mlf-reflection" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1F3E8F" stopOpacity="0.95" />
          <stop offset="0.7" stopColor="#2D52AC" stopOpacity="0.45" />
          <stop offset="1" stopColor="#2D52AC" stopOpacity="0" />
        </linearGradient>
        {/* the picture's own two shades stay inside the cloud */}
        <clipPath id="qf-mlf-cloud">
          <path d={CLOUD} />
        </clipPath>
      </defs>

      <g className="qf-ml-ink" filter="url(#qf-mlf-wash)">
        <path d={CLOUD} fill="#1F3E8F" />
        <g clipPath="url(#qf-mlf-cloud)">
          <path className="qf-ml-bleed" d="M440 20 C 330 24, 300 50, 292 84 C 284 118, 250 120, 246 150 C 244 176, 270 190, 262 216 L440 216 Z" fill="#4A70C9" opacity=".45" />
          <path className="qf-ml-bleed qf-ml-bleed-slow" d="M440 120 C 360 126, 340 150, 346 180 C 350 210, 330 226, 322 252 L440 252 Z" fill="#14296B" opacity=".5" />
        </g>
      </g>

      <g className="qf-ml-water" filter="url(#qf-mlf-wash)">
        <path d="M250 252 C 236 270, 214 280, 222 304 C 230 328, 204 342, 214 372 L400 372 C 410 346, 394 328, 404 304 C 412 280, 396 270, 404 252 Z" fill="url(#qf-mlf-reflection)" />
      </g>
      {/* the boat's water line: screen edge to screen edge */}
      <line x1="-600" y1="252" x2="1040" y2="252" stroke="#1F3E8F" strokeOpacity=".4" strokeWidth="1" />
      <g stroke="#EEEAE0" strokeWidth="1.6" strokeLinecap="round">
        <line className="qf-ml-shimmer" style={{ "--duration": "3.2s" }} x1="262" y1="262" x2="300" y2="262" />
        <line className="qf-ml-shimmer" style={{ "--duration": "4.1s" }} x1="300" y1="276" x2="352" y2="276" />
        <line className="qf-ml-shimmer" style={{ "--duration": "3.6s" }} x1="252" y1="290" x2="296" y2="290" />
        <line className="qf-ml-shimmer" style={{ "--duration": "4.8s" }} x1="316" y1="306" x2="366" y2="306" />
        <line className="qf-ml-shimmer" style={{ "--duration": "3.9s" }} x1="262" y1="322" x2="304" y2="322" />
        <line className="qf-ml-shimmer" style={{ "--duration": "5s" }} x1="326" y1="342" x2="372" y2="342" />
      </g>

      <g className="qf-ml-house">
        <rect x="204" y="250" width="148" height="4" fill="#20202E" />
        <rect x="226" y="184" width="28" height="66" fill="#E9E5DA" />
        <rect x="252" y="148" width="84" height="102" fill="#F8F5ED" />
        <polygon points="222,188 240,172 258,184 254,188 240,178 226,190" fill="#20202E" />
        <polygon points="246,152 294,126 342,154 336,158 294,134 252,158" fill="#20202E" />
        <rect x="262" y="166" width="8" height="11" fill="#20202E" />
        <rect x="318" y="166" width="8" height="11" fill="#20202E" />
        <rect x="318" y="196" width="10" height="13" fill="#20202E" />
        <rect x="234" y="204" width="6" height="9" fill="#20202E" />
        <path d="M280 250 V228 a11 11 0 0 1 22 0 V250 Z" fill="#20202E" />
      </g>

      <g className="qf-ml-tree">
        <path d="M334 252 C 332 236, 338 224, 344 212" fill="none" stroke="#3B2A2A" strokeWidth="3" strokeLinecap="round" />
        <g filter="url(#qf-mlf-soft)" fill="#C4243C">
          <circle cx="346" cy="196" r="18" />
          <circle cx="366" cy="208" r="13" />
          <circle cx="330" cy="190" r="12" />
          <circle cx="358" cy="180" r="12" />
        </g>
        <g filter="url(#qf-mlf-soft)" fill="#E2485E" opacity=".7">
          <circle cx="350" cy="192" r="8" />
          <circle cx="334" cy="194" r="6" />
        </g>
      </g>
      <ellipse className="qf-ml-petal" style={{ "--duration": "7s", "--delay": "-1s" }} cx="350" cy="206" rx="2.6" ry="1.6" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "9s", "--delay": "-5s" }} cx="364" cy="214" rx="2.2" ry="1.4" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "8s", "--delay": "-3s" }} cx="336" cy="204" rx="2.4" ry="1.5" fill="#C4243C" />
      <ellipse className="qf-ml-petal" style={{ "--duration": "10s", "--delay": "-7s" }} cx="356" cy="200" rx="2" ry="1.3" fill="#C4243C" />

      <g className="qf-ml-boat">
        <g transform="translate(32,243)">
          <g className="qf-ml-boat-bob">
            <path d="M0 0 L46 0 L38 9 L8 9 Z" fill="#4A2A25" />
            <path d="M12 0 L12 -15" stroke="#4A2A25" strokeWidth="1.6" strokeLinecap="round" />
            <path d="M12 -12 L30 -2 L12 -2 Z" fill="#B3243B" opacity=".9" />
          </g>
          <ellipse cx="23" cy="12" rx="30" ry="2.4" fill="#1F3E8F" opacity=".35" />
          <line x1="-8" y1="15" x2="54" y2="15" stroke="#1F3E8F" strokeOpacity=".35" strokeWidth="1" />
        </g>
      </g>
    </svg>
  );
}

export default function MobileLogin({
  username, setUsername, password, setPassword, show, setShow, error, busy, onSubmit,
}) {
  return (
    <main className="qf-mlogin">
      <InkWashArtwork />
      <FullInkWashArtwork />
      <div className="qf-ml-body">
        <h1 className="qf-ml-title">Login</h1>

        <form onSubmit={onSubmit} className="qf-ml-form">
          <div className="qf-ml-group">
            <label htmlFor="qf-ml-user" className="qf-ml-label">ইউজারনেম</label>
            <div className="qf-ml-field">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <circle cx="12" cy="8" r="4" />
                <path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" />
              </svg>
              <input
                id="qf-ml-user"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                placeholder="আপনার ইউজারনেম লিখুন"
              />
            </div>
          </div>

          <div className="qf-ml-group">
            <label htmlFor="qf-ml-pw" className="qf-ml-label">পাসওয়ার্ড</label>
            <div className="qf-ml-field">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="4" y="10" width="16" height="11" rx="2.5" />
                <path d="M8 10V7a4 4 0 0 1 8 0v3" />
              </svg>
              <input
                id="qf-ml-pw"
                type={show ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="আপনার পাসওয়ার্ড লিখুন"
              />
              <button
                type="button"
                className="qf-ml-eye"
                onClick={() => setShow((current) => !current)}
                aria-label={show ? "পাসওয়ার্ড লুকান" : "পাসওয়ার্ড দেখান"}
              >
                {show ? (
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M3 3l18 18" />
                    <path d="M10.6 5.1A10.4 10.4 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.5 6.6A17 17 0 0 0 2 12s3.6 7 10 7a10 10 0 0 0 4.4-1" />
                    <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
                  </svg>
                ) : (
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                )}
              </button>
            </div>
          </div>

          <div className="qf-ml-forgot">
            <Link to="/forgot-password" className="qf-ml-link">পাসওয়ার্ড ভুলে গেছেন?</Link>
          </div>

          {error && <div className="qf-ml-error" role="alert">{error}</div>}

          <button type="submit" disabled={busy} aria-busy={busy} className="qf-ml-cta">
            {busy ? (
              <>
                <span className="qf-ml-spinner" aria-hidden="true" />
                অপেক্ষা করুন…
              </>
            ) : "লগইন"}
          </button>
        </form>

        <div className="qf-ml-foot">
          নতুন ইউজার? <Link to="/signup" className="qf-ml-link">অ্যাকাউন্ট খুলুন</Link>
          <div className="mt-2">
            <a href="/legal/privacy.html" target="_blank" rel="noopener" className="qf-ml-link">গোপনীয়তা</a>
            {" · "}
            <a href="/legal/security.html" target="_blank" rel="noopener" className="qf-ml-link">নিরাপত্তা</a>
          </div>
        </div>
      </div>
    </main>
  );
}
