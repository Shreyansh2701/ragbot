/**
 * GlobalChatbot — Embeddable Chat Widget (Shadow DOM Encapsulated)
 * With animated Medic Doll lip-sync & TTS
 *
 * Single <script> tag integration using a chat-only public widget key:
 *   <script
 *     src="https://YOUR_DOMAIN/widget.js"
 *     data-api-url="https://YOUR_DOMAIN"
 *     data-api-key="wk_YOUR_WIDGET_KEY"
 *     data-title="Chat Assistant"
 *   ></script>
 *
 * Security & Encapsulation:
 *  - Fully rendered inside a Shadow DOM: immune to host CSS bleeding and protects host page styles.
 *  - Uses textContent exclusively for all text rendering (zero innerHTML/XSS).
 *  - Reads chat-only key from data-api-key / data-widget-key.
 */
(function () {
  "use strict";

  // --- Configuration ---
  const scriptTag = document.currentScript;
  const API_URL = (
    scriptTag?.getAttribute("data-api-url") ||
    (scriptTag?.src ? new URL(scriptTag.src).origin : "") ||
    ""
  ).replace(/\/+$/, "");

  // Public, chat-only widget key (prefixed with wk_test_ or wk_live_)
  const WIDGET_KEY =
    scriptTag?.getAttribute("data-api-key") ||
    scriptTag?.getAttribute("data-widget-key") ||
    "";

  const KB_ID = scriptTag?.getAttribute("data-kb-id") || "";
  const POSITION = scriptTag?.getAttribute("data-position") || "bottom-right";
  const TITLE = scriptTag?.getAttribute("data-title") || "Chat with us";
  const PERSIST_CHAT = scriptTag?.getAttribute("data-persist") !== "false";
  const ALLOW_LINKS = scriptTag?.getAttribute("data-allow-links") !== "false";

  // =====================================================================
  //  DOLL SVG (inline string — the full rigged chibi SVG)
  // =====================================================================
  const DOLL_SVG = `<svg id="medic-doll-svg" viewBox="0 0 800 800" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg" class="w-full h-full rounded-2xl" role="img" aria-label="Rigged Cute Casual Chibi Doll Vector Illustration">
    <defs>
      <radialGradient id="bgBlobGrad" cx="45%" cy="40%" r="60%">
        <stop offset="0%" stop-color="#ffe8ec"/>
        <stop offset="70%" stop-color="#fce2e5"/>
        <stop offset="100%" stop-color="#f9d6da"/>
      </radialGradient>
      <radialGradient id="groundShadowGrad" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="#e8b8c0" stop-opacity="0.65"/>
        <stop offset="65%" stop-color="#f4d4d9" stop-opacity="0.3"/>
        <stop offset="100%" stop-color="#fdf7f6" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="skinGrad" x1="20%" y1="10%" x2="80%" y2="95%">
        <stop offset="0%" stop-color="#ffd2be"/>
        <stop offset="55%" stop-color="#f8c3ae"/>
        <stop offset="100%" stop-color="#eba990"/>
      </linearGradient>
      <radialGradient id="blushLeftGrad" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="#f48c85" stop-opacity="0.68"/>
        <stop offset="100%" stop-color="#f8c3ae" stop-opacity="0"/>
      </radialGradient>
      <radialGradient id="blushRightGrad" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="#f48c85" stop-opacity="0.68"/>
        <stop offset="100%" stop-color="#f8c3ae" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="hairBaseGrad" x1="15%" y1="5%" x2="85%" y2="95%">
        <stop offset="0%" stop-color="#724839"/>
        <stop offset="48%" stop-color="#5d3a2e"/>
        <stop offset="100%" stop-color="#462a20"/>
      </linearGradient>
      <linearGradient id="hairHighlightGrad" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#875947" stop-opacity="0.7"/>
        <stop offset="100%" stop-color="#5d3a2e" stop-opacity="0"/>
      </linearGradient>
      <linearGradient id="sweaterLavenderGrad" x1="15%" y1="0%" x2="85%" y2="100%">
        <stop offset="0%" stop-color="#b9a8f5"/>
        <stop offset="55%" stop-color="#9e8be6"/>
        <stop offset="100%" stop-color="#816dd1"/>
      </linearGradient>
      <linearGradient id="sweaterTrimGrad" x1="0%" y1="0%" x2="0%" y2="100%">
        <stop offset="0%" stop-color="#d2c6fa"/>
        <stop offset="100%" stop-color="#a896eb"/>
      </linearGradient>
      <linearGradient id="denimBlueGrad" x1="15%" y1="0%" x2="85%" y2="100%">
        <stop offset="0%" stop-color="#7c96c4"/>
        <stop offset="58%" stop-color="#5f7ab0"/>
        <stop offset="100%" stop-color="#486194"/>
      </linearGradient>
      <linearGradient id="clipCoralGrad" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#ff9a92"/>
        <stop offset="100%" stop-color="#e8534a"/>
      </linearGradient>
      <radialGradient id="eyeIrisGrad" cx="35%" cy="30%" r="65%">
        <stop offset="0%" stop-color="#5c3d37"/>
        <stop offset="55%" stop-color="#3e2723"/>
        <stop offset="100%" stop-color="#271613"/>
      </radialGradient>
      <filter id="softDropShadow" x="-15%" y="-15%" width="130%" height="130%">
        <feDropShadow dx="0" dy="6" stdDeviation="6" flood-color="#462a20" flood-opacity="0.1"/>
      </filter>
    </defs>

    <!-- Backdrop Layer (transparent) -->
    <g id="backdrop-layer">
      <rect x="0" y="0" width="800" height="800" fill="none"/>
    </g>

    <!-- Root Rigged Doll Group -->
    <g id="doll-root" transform="translate(0, 0) rotate(0 400 420) scale(1)">

      <!-- LEGS & SHOES GROUP -->
      <g id="legs-group">
        <g id="leg-left">
          <path d="M 324 532 L 398 532 L 392 678 C 391 685, 384 689, 374 689 L 330 689 C 320 689, 314 683, 315 674 Z" fill="url(#denimBlueGrad)" stroke="#435a8a" stroke-width="1.6"/>
          <path d="M 384 538 L 380 676" stroke="#435a8a" stroke-width="2" stroke-dasharray="4 3" opacity="0.6" fill="none"/>
          <path d="M 328 544 L 323 674" stroke="#9ab2de" stroke-width="2.5" stroke-linecap="round" opacity="0.45" fill="none"/>
          <rect x="313" y="672" width="80" height="17" rx="6" fill="#7c96c4" stroke="#435a8a" stroke-width="1.5"/>
        </g>
        <g id="leg-right">
          <path d="M 412 532 L 486 532 L 508 674 C 510 683, 503 689, 493 689 L 448 689 C 438 689, 431 684, 429 676 Z" fill="url(#denimBlueGrad)" stroke="#435a8a" stroke-width="1.6"/>
          <path d="M 424 538 L 440 676" stroke="#435a8a" stroke-width="2" stroke-dasharray="4 3" opacity="0.6" fill="none"/>
          <path d="M 476 544 L 495 674" stroke="#9ab2de" stroke-width="2.5" stroke-linecap="round" opacity="0.45" fill="none"/>
          <rect x="428" y="672" width="82" height="17" rx="6" transform="rotate(-3 469 680)" fill="#7c96c4" stroke="#435a8a" stroke-width="1.5"/>
        </g>
        <g id="denim-waist">
          <path d="M 324 522 C 362 528, 448 528, 486 522 L 490 554 C 448 560, 362 560, 320 554 Z" fill="url(#denimBlueGrad)" stroke="#435a8a" stroke-width="1.6"/>
          <path d="M 324 535 C 362 541, 448 541, 486 535" stroke="#9ab2de" stroke-width="1.8" stroke-dasharray="4 3" fill="none"/>
          <circle cx="406" cy="530" r="4.5" fill="#f7c873" stroke="#b5832d" stroke-width="1.2"/>
          <path d="M 325 544 C 340 546, 352 553, 356 564" stroke="#435a8a" stroke-width="1.8" fill="none" stroke-linecap="round"/>
          <path d="M 485 544 C 470 546, 458 553, 454 564" stroke="#435a8a" stroke-width="1.8" fill="none" stroke-linecap="round"/>
        </g>
        <g id="shoe-left">
          <path d="M 294 708 C 294 720, 304 726, 322 726 L 386 726 C 398 726, 405 720, 405 711 L 405 704 L 294 704 Z" fill="#e2dce0" stroke="#cfc7cc" stroke-width="1.5"/>
          <path d="M 295 705 C 295 684, 316 671, 344 671 C 362 671, 376 677, 386 686 C 397 690, 405 696, 405 705 C 405 711, 396 714, 382 714 L 306 714 C 299 714, 295 710, 295 705 Z" fill="#ffffff" stroke="#dfd8dc" stroke-width="1.8"/>
          <path d="M 314 702 C 334 696, 356 697, 376 704" stroke="#9e8be6" stroke-width="4" stroke-linecap="round" fill="none"/>
          <path d="M 358 677 C 368 678, 377 681, 384 686" stroke="#d8cfd4" stroke-width="2.5" stroke-linecap="round" fill="none"/>
          <path d="M 364 684 C 373 685, 381 688, 388 692" stroke="#d8cfd4" stroke-width="2.5" stroke-linecap="round" fill="none"/>
        </g>
        <g id="shoe-right">
          <path d="M 435 704 L 546 704 L 546 711 C 546 720, 538 726, 525 726 L 456 726 C 442 726, 435 720, 435 708 Z" fill="#e2dce0" stroke="#cfc7cc" stroke-width="1.5"/>
          <path d="M 435 705 C 435 696, 443 690, 454 686 C 464 677, 478 671, 496 671 C 524 671, 545 684, 545 705 C 545 710, 541 714, 534 714 L 458 714 C 444 714, 435 711, 435 705 Z" fill="#ffffff" stroke="#dfd8dc" stroke-width="1.8"/>
          <path d="M 464 704 C 484 697, 506 696, 526 702" stroke="#9e8be6" stroke-width="4" stroke-linecap="round" fill="none"/>
          <path d="M 456 686 C 463 681, 472 678, 482 677" stroke="#d8cfd4" stroke-width="2.5" stroke-linecap="round" fill="none"/>
          <path d="M 452 692 C 459 688, 467 685, 476 684" stroke="#d8cfd4" stroke-width="2.5" stroke-linecap="round" fill="none"/>
        </g>
      </g>

      <!-- TORSO GROUP -->
      <g id="torso-group">
        <g id="arm-right">
          <path d="M 334 398 L 234 452 L 258 496 L 342 448 Z" fill="url(#sweaterLavenderGrad)" stroke="#7561c4" stroke-width="1.6" stroke-linejoin="round"/>
          <ellipse cx="246" cy="474" rx="13" ry="24" transform="rotate(-28 246 474)" fill="url(#sweaterTrimGrad)" stroke="#7561c4" stroke-width="1.5"/>
          <ellipse cx="244" cy="474" rx="8" ry="16" transform="rotate(-28 244 474)" fill="#e8b8a6"/>
          <g id="hand-right">
            <path d="M 238 464 C 226 450, 210 442, 202 448 C 196 453, 202 464, 218 474 Z" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.5"/>
            <path d="M 242 466 C 226 461, 199 462, 188 470 C 182 475, 186 488, 202 492 C 216 496, 232 494, 244 486 Z" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.5"/>
            <path d="M 196 467 C 181 462, 170 464, 169 469 C 168 474, 180 477, 194 477" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round"/>
            <path d="M 194 475 C 177 473, 165 476, 165 481 C 165 486, 178 487, 193 485" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round"/>
            <path d="M 197 483 C 182 484, 172 488, 173 493 C 174 498, 186 497, 200 492" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round"/>
            <path d="M 208 476 C 216 476, 223 479, 227 483" stroke="#df9e86" stroke-width="1.4" stroke-linecap="round" fill="none"/>
          </g>
        </g>
        <g id="arm-left">
          <path d="M 478 398 L 566 466 L 534 504 L 468 446 Z" fill="url(#sweaterLavenderGrad)" stroke="#7561c4" stroke-width="1.6" stroke-linejoin="round"/>
          <ellipse cx="550" cy="485" rx="13" ry="23" transform="rotate(38 550 485)" fill="url(#sweaterTrimGrad)" stroke="#7561c4" stroke-width="1.5"/>
          <ellipse cx="551" cy="486" rx="8" ry="15" transform="rotate(38 551 486)" fill="#e8b8a6"/>
          <g id="hand-left">
            <path d="M 548 482 C 564 484, 578 494, 580 508 C 582 520, 572 528, 560 526 C 548 524, 538 514, 538 498 Z" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.5"/>
            <path d="M 544 492 C 534 498, 530 508, 536 514 C 541 518, 548 512, 550 502" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round"/>
            <path d="M 556 512 C 558 519, 562 524, 566 525" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round" fill="none"/>
            <path d="M 565 508 C 568 515, 572 521, 575 522" stroke="#dfa088" stroke-width="1.4" stroke-linecap="round" fill="none"/>
          </g>
        </g>
        <g id="sweater-body">
          <path d="M 332 394 C 356 388, 456 388, 480 394 L 492 524 C 452 532, 360 532, 320 524 Z" fill="url(#sweaterLavenderGrad)" stroke="#7561c4" stroke-width="1.6" stroke-linejoin="round"/>
          <path d="M 321 510 C 360 518, 452 518, 491 510 L 492 526 C 452 534, 360 534, 320 526 Z" fill="url(#sweaterTrimGrad)" stroke="#7561c4" stroke-width="1.5"/>
          <path d="M 346 515 L 346 527 M 376 518 L 376 530 M 406 519 L 406 531 M 436 518 L 436 530 M 466 515 L 466 527" stroke="#7561c4" stroke-width="1.4" stroke-linecap="round" opacity="0.55"/>
          <path d="M 366 392 C 374 416, 398 422, 406 406 C 414 422, 438 416, 446 392 C 424 398, 388 398, 366 392 Z" fill="#ffffff" stroke="#dcd4e8" stroke-width="1.5" stroke-linejoin="round"/>
          <line x1="406" y1="410" x2="406" y2="512" stroke="#7561c4" stroke-width="1.5" opacity="0.55"/>
          <circle cx="406" cy="432" r="4" fill="#fff8f9" stroke="#7561c4" stroke-width="1.3"/>
          <circle cx="406" cy="458" r="4" fill="#fff8f9" stroke="#7561c4" stroke-width="1.3"/>
          <circle cx="406" cy="484" r="4" fill="#fff8f9" stroke="#7561c4" stroke-width="1.3"/>
          <path d="M 344 414 C 340 444, 338 474, 336 502" stroke="#d5c9fc" stroke-width="3.5" stroke-linecap="round" opacity="0.55" fill="none"/>
        </g>
      </g>

      <!-- HEAD GROUP -->
      <g id="head-group">
        <!-- Hair Back -->
        <g id="hair-back">
          <path d="M 250 156 C 228 186, 224 234, 234 274 C 242 306, 258 336, 286 350 C 304 358, 326 360, 346 354 L 462 354 C 482 360, 504 358, 522 350 C 550 336, 566 306, 574 274 C 584 234, 580 186, 558 156 C 528 114, 468 94, 404 94 C 340 94, 280 114, 250 156 Z" fill="url(#hairBaseGrad)" stroke="#3e251c" stroke-width="1.8"/>
          <path d="M 386 98 C 394 82, 416 78, 428 89 C 420 91, 412 96, 408 103 C 400 101, 392 100, 386 98 Z" fill="url(#hairBaseGrad)" stroke="#3e251c" stroke-width="1.6" stroke-linejoin="round"/>
          <path d="M 278 144 C 314 114, 360 105, 404 106 C 448 105, 494 114, 530 144" fill="none" stroke="#875947" stroke-width="5" stroke-linecap="round" opacity="0.55"/>
          <path d="M 252 204 C 242 236, 246 276, 266 310" fill="none" stroke="#754b3c" stroke-width="4.5" stroke-linecap="round" opacity="0.55"/>
          <path d="M 556 204 C 566 236, 562 276, 542 310" fill="none" stroke="#754b3c" stroke-width="4.5" stroke-linecap="round" opacity="0.55"/>
        </g>

        <!-- Neck -->
        <path d="M 380 356 L 430 356 L 434 398 L 376 398 Z" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.4"/>
        <path d="M 382 363 Q 405 376 428 363" fill="none" stroke="#e2a189" stroke-width="4" opacity="0.6"/>

        <!-- Ears -->
        <g id="ears">
          <g id="ear-left">
            <ellipse cx="534" cy="296" rx="22" ry="28" transform="rotate(10 534 296)" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.6"/>
            <path d="M 528 284 C 538 284, 542 294, 536 304 C 532 310, 526 308, 525 302" fill="none" stroke="#df9d84" stroke-width="2.4" stroke-linecap="round"/>
          </g>
          <g id="ear-right">
            <ellipse cx="274" cy="296" rx="22" ry="28" transform="rotate(-10 274 296)" fill="url(#skinGrad)" stroke="#dfa088" stroke-width="1.6"/>
            <path d="M 280 284 C 270 284, 266 294, 272 304 C 276 310, 282 308, 283 302" fill="none" stroke="#df9d84" stroke-width="2.4" stroke-linecap="round"/>
          </g>
        </g>

        <!-- Face Base -->
        <g id="face-base">
          <path d="M 278 242 C 278 176, 332 146, 404 146 C 476 146, 530 176, 530 242 C 530 318, 482 372, 404 372 C 326 372, 278 318, 278 242 Z" fill="url(#skinGrad)" stroke="#e2a58e" stroke-width="1.6"/>
          <path d="M 401 290 C 403 294, 407 294, 409 290" fill="none" stroke="#de9d85" stroke-width="2.2" stroke-linecap="round"/>
        </g>

        <!-- Blush -->
        <g id="blush">
          <ellipse cx="322" cy="306" rx="28" ry="16" fill="url(#blushRightGrad)"/>
          <ellipse cx="486" cy="306" rx="28" ry="16" fill="url(#blushLeftGrad)"/>
        </g>

        <!-- Eyebrows -->
        <g id="eyebrows">
          <g id="brow-right">
            <path d="M 326 232 C 336 218, 358 216, 370 226" fill="none" stroke="#3e2723" stroke-width="5.5" stroke-linecap="round"/>
          </g>
          <g id="brow-left">
            <path d="M 438 226 C 450 216, 472 218, 482 232" fill="none" stroke="#3e2723" stroke-width="5.5" stroke-linecap="round"/>
          </g>
        </g>

        <!-- Eyes Group -->
        <g id="eyes-group">
          <g id="eye-right">
            <g id="eye-right-open" style="display: inline;">
              <ellipse cx="350" cy="266" rx="26" ry="30" fill="url(#eyeIrisGrad)"/>
              <circle cx="340" cy="254" r="9.5" fill="#ffffff"/>
              <circle cx="358" cy="274" r="4.2" fill="#ffffff" opacity="0.92"/>
              <path d="M 323 260 C 327 238, 352 232, 375 244" fill="none" stroke="#2d1916" stroke-width="4.5" stroke-linecap="round"/>
              <path d="M 324 258 L 316 254" stroke="#2d1916" stroke-width="3.2" stroke-linecap="round"/>
            </g>
            <g id="eye-right-closed" style="display: none;">
              <path d="M 325 268 C 338 252, 362 252, 374 268" fill="none" stroke="#2d1916" stroke-width="5.2" stroke-linecap="round"/>
              <path d="M 328 265 L 317 260" stroke="#2d1916" stroke-width="3.4" stroke-linecap="round"/>
              <path d="M 334 260 L 324 252" stroke="#2d1916" stroke-width="3" stroke-linecap="round"/>
            </g>
          </g>
          <g id="eye-left">
            <g id="eye-left-open" style="display: inline;">
              <ellipse cx="458" cy="266" rx="26" ry="30" fill="url(#eyeIrisGrad)"/>
              <circle cx="448" cy="254" r="9.5" fill="#ffffff"/>
              <circle cx="466" cy="274" r="4.2" fill="#ffffff" opacity="0.92"/>
              <path d="M 485 260 C 481 238, 456 232, 433 244" fill="none" stroke="#2d1916" stroke-width="4.5" stroke-linecap="round"/>
              <path d="M 484 258 L 492 254" stroke="#2d1916" stroke-width="3.2" stroke-linecap="round"/>
            </g>
            <g id="eye-left-closed" style="display: none;">
              <path d="M 434 268 C 446 252, 470 252, 483 268" fill="none" stroke="#2d1916" stroke-width="5.2" stroke-linecap="round"/>
              <path d="M 480 265 L 491 260" stroke="#2d1916" stroke-width="3.4" stroke-linecap="round"/>
              <path d="M 474 260 L 484 252" stroke="#2d1916" stroke-width="3" stroke-linecap="round"/>
            </g>
          </g>
        </g>

        <!-- Mouth Group (Multi-Viseme Shapes for Lip-Sync) -->
        <g id="mouth">
          <!-- 1. Open happy smile (Default) -->
          <g id="mouth-smile" data-viseme="smile" style="display: inline;">
            <path d="M 382 310 C 388 338, 420 338, 426 310 C 412 314, 396 314, 382 310 Z" fill="#9e2a2b" stroke="#d9534f" stroke-width="2" stroke-linejoin="round"/>
            <path d="M 390 325 C 396 318, 412 318, 418 325 C 412 332, 396 332, 390 325 Z" fill="#f48c9d"/>
          </g>
          <!-- 2. Soft closed resting smile (Idle) -->
          <g id="mouth-idle" data-viseme="idle" style="display: none;">
            <path d="M 386 316 C 396 326, 412 326, 422 316" fill="none" stroke="#9e2a2b" stroke-width="4.2" stroke-linecap="round"/>
            <path d="M 398 325 C 402 327, 406 327, 410 325" fill="none" stroke="#e59b84" stroke-width="2" stroke-linecap="round"/>
          </g>
          <!-- 3. Wide open "AH / A" vowel viseme -->
          <g id="mouth-ah" data-viseme="ah" style="display: none;">
            <path d="M 385 310 C 385 344, 423 344, 423 310 C 411 312, 397 312, 385 310 Z" fill="#8b2022" stroke="#d9534f" stroke-width="2" stroke-linejoin="round"/>
            <path d="M 390 311 Q 404 316 418 311" fill="#fff8f8" opacity="0.9"/>
            <path d="M 391 329 C 397 321, 411 321, 417 329 C 411 337, 397 337, 391 329 Z" fill="#f48c9d"/>
          </g>
          <!-- 4. Stretched "EE / I" vowel viseme -->
          <g id="mouth-ee" data-viseme="ee" style="display: none;">
            <path d="M 378 313 C 384 331, 424 331, 430 313 C 414 316, 394 316, 378 313 Z" fill="#9e2a2b" stroke="#d9534f" stroke-width="2" stroke-linejoin="round"/>
            <path d="M 384 315 Q 404 321 424 315 L 421 321 Q 404 325 387 321 Z" fill="#fff9f9"/>
          </g>
          <!-- 5. Rounded puckered "OH / U" vowel viseme -->
          <g id="mouth-oh" data-viseme="oh" style="display: none;">
            <ellipse cx="404" cy="321" rx="12" ry="14" fill="#8b2022" stroke="#d9534f" stroke-width="2.2"/>
            <ellipse cx="404" cy="328" rx="7" ry="4.5" fill="#f48c9d"/>
          </g>
          <!-- 6. Closed consonant "M / B / P" viseme -->
          <g id="mouth-mbp" data-viseme="mbp" style="display: none;">
            <path d="M 385 318 Q 404 314 423 318" fill="none" stroke="#9e2a2b" stroke-width="4.5" stroke-linecap="round"/>
            <path d="M 393 323 Q 404 326 415 323" fill="none" stroke="#e29482" stroke-width="2.2" stroke-linecap="round"/>
          </g>
        </g>

        <!-- Hair Front (Bangs & Clips) -->
        <g id="hair-front">
          <path d="M 404 146 C 396 124, 372 104, 336 106 C 304 108, 274 128, 258 162 C 246 188, 248 232, 264 274 C 276 254, 288 224, 310 208 C 324 226, 344 232, 364 216 C 380 202, 394 174, 404 146 Z" fill="url(#hairBaseGrad)" stroke="#3e251c" stroke-width="1.6"/>
          <path d="M 404 146 C 412 124, 436 104, 472 106 C 504 108, 534 128, 550 162 C 562 188, 560 232, 544 274 C 532 254, 520 224, 498 208 C 484 226, 464 232, 444 216 C 428 202, 414 174, 404 146 Z" fill="url(#hairBaseGrad)" stroke="#3e251c" stroke-width="1.6"/>
          <path d="M 346 122 C 316 126, 288 148, 274 182" fill="none" stroke="#8b5c4a" stroke-width="4" stroke-linecap="round" opacity="0.65"/>
          <path d="M 462 122 C 492 126, 520 148, 534 182" fill="none" stroke="#8b5c4a" stroke-width="4" stroke-linecap="round" opacity="0.65"/>
          <path d="M 294 176 C 282 194, 276 218, 276 240" fill="none" stroke="#7c5040" stroke-width="3.2" stroke-linecap="round" opacity="0.55"/>
          <path d="M 514 176 C 526 194, 532 218, 532 240" fill="none" stroke="#7c5040" stroke-width="3.2" stroke-linecap="round" opacity="0.55"/>
          <g id="hair-clips" transform="translate(502, 174) rotate(30)">
            <rect x="-14" y="-4" width="28" height="7" rx="3.5" fill="url(#clipCoralGrad)" stroke="#c73e36" stroke-width="1"/>
            <rect x="-11" y="6" width="24" height="6" rx="3" fill="#ffd166" stroke="#d49b24" stroke-width="1"/>
          </g>
        </g>
      </g>
    </g>
  </svg>`;

  // --- Shadow DOM Styles (Cohere 2026 System) ---
  const STYLES = `
    :host {
      all: initial;
      font-family: 'Unica77 Cohere Web', 'Inter', Arial, ui-sans-serif, system-ui, sans-serif;
      color: #212121;
      -webkit-font-smoothing: antialiased;
    }
    *, *::before, *::after {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      font-family: inherit;
    }
    ::selection {
      background: #003c33;
      color: #ffffff;
    }
    #gcb-widget-container {
      position: fixed;
      ${POSITION === "bottom-left" ? "left: 24px;" : "right: 24px;"}
      bottom: 24px;
      z-index: 2147483647;
      display: flex;
      flex-direction: column;
      align-items: flex-end;
    }

    /* ========== OPEN LAYOUT: chat + doll side-by-side ========== */
    #gcb-open-layout {
      display: none;
      flex-direction: row;
      align-items: flex-end;
      gap: 0;
      position: absolute;
      bottom: 74px;
      ${POSITION === "bottom-left" ? "left: 0;" : "right: 0;"}
      animation: gcb-slide-up 0.28s cubic-bezier(0.16, 1, 0.3, 1);
    }
    #gcb-open-layout.open {
      display: flex;
    }

    /* ========== DOLL CONTAINER ========== */
    #gcb-doll-container {
      width: 180px;
      height: 220px;
      flex-shrink: 0;
      display: flex;
      align-items: flex-end;
      justify-content: center;
      position: relative;
      cursor: default;
      margin-right: -8px;
      z-index: 1;
      /* Gentle idle breathing animation */
      animation: gcb-doll-breathe 3s ease-in-out infinite;
    }
    @keyframes gcb-doll-breathe {
      0%, 100% { transform: translateY(0); }
      50% { transform: translateY(-3px); }
    }
    #gcb-doll-container.speaking {
      animation: gcb-doll-bounce 0.5s ease-in-out infinite;
    }
    @keyframes gcb-doll-bounce {
      0%, 100% { transform: translateY(0) rotate(0deg); }
      25% { transform: translateY(-4px) rotate(-1deg); }
      75% { transform: translateY(-2px) rotate(1deg); }
    }
    #gcb-doll-container svg {
      width: 100%;
      height: 100%;
    }

    /* Speech bubble from doll */
    #gcb-doll-speech {
      display: none;
      align-items: center;
      gap: 6px;
      position: absolute;
      top: -10px;
      left: 50%;
      transform: translateX(-50%);
      background: #17171c;
      border: 1.5px solid #ff7759;
      border-radius: 30px;
      padding: 5px 12px;
      font-size: 11px;
      color: #ffffff;
      font-weight: 500;
      white-space: nowrap;
      box-shadow: 0 6px 16px rgba(23, 23, 28, 0.22);
      animation: gcb-pop 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    #gcb-doll-speech.show {
      display: inline-flex;
    }
    #gcb-doll-speech.listening {
      border-color: #003c33;
      background: #003c33;
    }
    #gcb-doll-speech.listening::after {
      border-top-color: #003c33;
    }
    #gcb-doll-speech.listening .gcb-speech-dot {
      background: #ff7759;
      animation: gcb-dot-pulse 1.2s ease-in-out infinite;
    }
    @keyframes gcb-dot-pulse {
      0%, 100% { transform: scale(1); opacity: 1; }
      50% { transform: scale(1.4); opacity: 0.65; }
    }
    .gcb-speech-dot {
      width: 6px;
      height: 6px;
      border-radius: 50%;
      background: #ff7759;
      flex-shrink: 0;
    }
    @keyframes gcb-pop {
      from { transform: translateX(-50%) scale(0.6); opacity: 0; }
      to { transform: translateX(-50%) scale(1); opacity: 1; }
    }
    #gcb-doll-speech::after {
      content: '';
      position: absolute;
      bottom: -7px;
      left: 50%;
      transform: translateX(-50%);
      width: 0;
      height: 0;
      border-left: 6px solid transparent;
      border-right: 6px solid transparent;
      border-top: 7px solid #ff7759;
    }

    /* ========== CHAT WINDOW ========== */
    #gcb-chat-window {
      width: 380px;
      max-width: calc(100vw - 32px);
      height: 540px;
      max-height: calc(100vh - 120px);
      border-radius: 10px;
      overflow: hidden;
      border: 1px solid #d9d9dd;
      box-shadow: 0 20px 48px -12px rgba(23, 23, 28, 0.22);
      background: #ffffff;
      display: flex;
      flex-direction: column;
      flex-shrink: 0;
    }
    @keyframes gcb-slide-up {
      from { opacity: 0; transform: translateY(14px) scale(0.97); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }

    /* ========== TOGGLE BUTTON ========== */
    #gcb-toggle-btn {
      width: 58px;
      height: 58px;
      border-radius: 50%;
      border: 1px solid rgba(255, 255, 255, 0.16);
      cursor: pointer;
      background: #17171c;
      color: #ffffff;
      box-shadow: 0 8px 24px rgba(23, 23, 28, 0.28);
      transition: background 0.2s, transform 0.2s cubic-bezier(0.34, 1.56, 0.64, 1);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    #gcb-toggle-btn:hover {
      background: #003c33;
      transform: translateY(-2px);
    }
    #gcb-toggle-btn svg {
      width: 24px;
      height: 24px;
      fill: #ffffff;
      transition: transform 0.2s;
    }

    /* ========== HEADER ========== */
    #gcb-header {
      background: #003c33;
      color: #ffffff;
      padding: 14px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1px solid rgba(255, 255, 255, 0.12);
    }
    .gcb-header-title {
      font-family: 'CohereText', 'Space Grotesk', 'Inter', ui-sans-serif, system-ui, sans-serif;
      font-size: 16px;
      font-weight: 400;
      letter-spacing: -0.01em;
    }
    .gcb-header-status {
      font-size: 11px;
      color: #edfce9;
      display: flex;
      align-items: center;
      gap: 5px;
      margin-top: 2px;
    }
    .gcb-dot {
      width: 6px;
      height: 6px;
      background: #edfce9;
      border-radius: 50%;
    }
    #gcb-close-btn {
      background: rgba(255, 255, 255, 0.12);
      border: 1px solid rgba(255, 255, 255, 0.14);
      color: #ffffff;
      width: 30px;
      height: 30px;
      border-radius: 50%;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.2s;
    }
    #gcb-close-btn:hover {
      background: rgba(255, 255, 255, 0.24);
    }

    /* Speaker/mute button */
    #gcb-speaker-btn {
      background: rgba(255, 255, 255, 0.12);
      border: 1px solid rgba(255, 255, 255, 0.14);
      color: #ffffff;
      width: 30px;
      height: 30px;
      border-radius: 50%;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.2s;
      margin-right: 6px;
    }
    #gcb-speaker-btn:hover {
      background: rgba(255, 255, 255, 0.24);
    }

    /* ========== MESSAGES ========== */
    #gcb-messages {
      flex: 1;
      overflow-y: auto;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      background: #ffffff;
      scroll-behavior: smooth;
    }
    #gcb-messages::-webkit-scrollbar {
      width: 5px;
    }
    #gcb-messages::-webkit-scrollbar-thumb {
      background: #d9d9dd;
      border-radius: 9999px;
    }
    .gcb-msg-row {
      display: flex;
      gap: 8px;
      max-width: 88%;
    }
    .gcb-msg-row.user {
      align-self: flex-end;
      flex-direction: row-reverse;
    }
    .gcb-msg-row.bot {
      align-self: flex-start;
    }
    .gcb-avatar {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      background: #003c33;
      color: #edfce9;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      margin-top: 2px;
    }
    .gcb-msg {
      padding: 10px 14px;
      font-size: 14px;
      line-height: 1.5;
      word-break: break-word;
    }
    .gcb-msg.user {
      background: #17171c;
      color: #ffffff;
      border-radius: 16px 16px 4px 16px;
    }
    .gcb-msg.bot {
      background: #eeece7;
      color: #212121;
      border: 1px solid #d9d9dd;
      border-radius: 16px 16px 16px 4px;
    }
    .gcb-msg.bot a {
      color: #1863dc;
      text-decoration: underline;
      text-decoration-color: rgba(24, 99, 220, 0.35);
      text-underline-offset: 2px;
      word-break: break-all;
      transition: text-decoration-color 0.2s;
    }
    .gcb-msg.bot a:hover {
      text-decoration-color: #1863dc;
    }
    .gcb-msg.bot strong {
      font-weight: 600;
      color: #17171c;
    }
    .gcb-msg.bot em {
      font-style: italic;
    }
    .gcb-msg.system {
      align-self: center;
      background: #fff5f5;
      color: #b30000;
      border: 1px solid rgba(179, 0, 0, 0.25);
      border-radius: 8px;
      font-size: 12px;
      padding: 6px 12px;
      text-align: center;
    }
    .gcb-typing {
      align-self: flex-start;
      padding: 10px 14px;
      background: #eeece7;
      border: 1px solid #d9d9dd;
      border-radius: 16px 16px 16px 4px;
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .gcb-typing span {
      display: inline-block;
      width: 6px;
      height: 6px;
      background: #003c33;
      border-radius: 50%;
      animation: gcb-bounce 1.3s infinite ease-in-out both;
    }
    .gcb-typing span:nth-child(1) { animation-delay: -0.32s; }
    .gcb-typing span:nth-child(2) { animation-delay: -0.16s; }
    @keyframes gcb-bounce {
      0%, 80%, 100% { transform: scale(0.4); opacity: 0.4; }
      40% { transform: scale(1); opacity: 1; }
    }

    /* ========== QUEUED QUESTIONS ========== */
    #gcb-queue-container {
      display: none;
      flex-direction: column;
      gap: 6px;
      padding: 8px 14px;
      border-top: 1px solid #d9d9dd;
      background: #f7f6f2;
    }
    #gcb-queue-container.show {
      display: flex;
    }
    .gcb-queue-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: #003c33;
      font-weight: 600;
    }
    .gcb-queue-hint {
      text-transform: none;
      letter-spacing: 0;
      font-weight: 400;
      color: #616161;
    }
    .gcb-queue-list {
      display: flex;
      flex-direction: column;
      gap: 4px;
      max-height: 92px;
      overflow-y: auto;
    }
    .gcb-queue-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      background: #ffffff;
      border: 1px solid #d9d9dd;
      border-radius: 6px;
      padding: 5px 8px;
      font-size: 12px;
      color: #212121;
    }
    .gcb-queue-item-left {
      display: flex;
      align-items: center;
      gap: 6px;
      min-width: 0;
    }
    .gcb-queue-index {
      font-size: 10px;
      font-weight: 600;
      color: #003c33;
      flex-shrink: 0;
    }
    .gcb-queue-text {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .gcb-queue-remove {
      background: transparent;
      border: none;
      color: #616161;
      cursor: pointer;
      width: 20px;
      height: 20px;
      border-radius: 4px;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      font-size: 14px;
      line-height: 1;
    }
    .gcb-queue-remove:hover {
      background: #fff5f5;
      color: #b30000;
    }

    /* ========== VOICE STATUS ========== */
    #gcb-voice-status {
      display: none;
      align-items: center;
      gap: 8px;
      padding: 7px 14px;
      font-size: 12px;
      line-height: 1.35;
      border-top: 1px solid #d9d9dd;
    }
    #gcb-voice-status.show {
      display: flex;
    }
    #gcb-voice-status.listening {
      background: #edfce9;
      color: #003c33;
    }
    #gcb-voice-status.error {
      background: #fff5f5;
      color: #b30000;
    }
    .gcb-voice-status-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #ff7759;
      flex-shrink: 0;
      animation: gcb-dot-pulse 1.2s ease-in-out infinite;
    }

    /* ========== INPUT ========== */
    #gcb-input-area {
      display: flex;
      align-items: flex-end;
      padding: 12px 14px;
      border-top: 1px solid #d9d9dd;
      background: #ffffff;
      gap: 8px;
    }
    #gcb-input {
      flex: 1;
      border: 1px solid #d9d9dd;
      border-radius: 8px;
      padding: 9px 14px;
      font-size: 14px;
      line-height: 1.4;
      outline: none;
      resize: none;
      min-height: 40px;
      max-height: 112px;
      overflow-y: auto;
      color: #212121;
      background: #ffffff;
      caret-color: #17171c;
      transition: border-color 0.2s, box-shadow 0.2s;
    }
    #gcb-input:focus {
      border-color: #9b60aa;
      box-shadow: 0 0 0 2px rgba(76, 110, 230, 0.16);
    }
    #gcb-mic-btn {
      width: 40px;
      height: 40px;
      border-radius: 32px;
      border: 1px solid #d9d9dd;
      background: #ffffff;
      color: #616161;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      transition: background 0.15s, border-color 0.15s, color 0.15s, box-shadow 0.15s;
    }
    #gcb-mic-btn:hover:not(:disabled) {
      border-color: #17171c;
      color: #17171c;
      background: #eeece7;
    }
    #gcb-mic-btn:focus-visible {
      outline: 2px solid #4c6ee6;
      outline-offset: 2px;
    }
    #gcb-mic-btn.listening {
      background: #ff7759;
      border-color: #ff7759;
      color: #ffffff;
      animation: gcb-mic-pulse 1.5s ease-in-out infinite;
    }
    #gcb-mic-btn.listening:hover:not(:disabled) {
      background: #e55b3c;
      border-color: #e55b3c;
      color: #ffffff;
    }
    #gcb-mic-btn.unsupported {
      opacity: 0.55;
    }
    #gcb-mic-btn:disabled {
      opacity: 0.4;
      cursor: not-allowed;
    }
    @keyframes gcb-mic-pulse {
      0%, 100% { box-shadow: 0 0 0 0 rgba(255, 119, 89, 0.45); }
      50% { box-shadow: 0 0 0 6px rgba(255, 119, 89, 0); }
    }
    #gcb-send-btn {
      width: 40px;
      height: 40px;
      border-radius: 32px;
      border: none;
      background: #17171c;
      color: #ffffff;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      transition: background 0.15s, opacity 0.2s;
    }
    #gcb-send-btn:hover:not(:disabled) {
      background: #003c33;
    }
    #gcb-send-btn:disabled {
      opacity: 0.4;
      cursor: not-allowed;
    }
    #gcb-send-btn svg {
      width: 16px;
      height: 16px;
      fill: #ffffff;
      margin-left: 2px;
    }

    /* ========== RESPONSIVE ========== */
    @media (max-width: 640px) {
      #gcb-doll-container {
        display: none;
      }
      #gcb-chat-window {
        width: calc(100vw - 32px);
      }
    }
  `;

  // --- Attach Shadow DOM Host ---
  const host = document.createElement("div");
  host.id = "globalchatbot-widget-host";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });

  // Stylesheet
  const styleEl = document.createElement("style");
  styleEl.textContent = STYLES;
  shadow.appendChild(styleEl);

  // Widget Container inside Shadow DOM
  const container = document.createElement("div");
  container.id = "gcb-widget-container";

  // =====================================================================
  //  OPEN LAYOUT (doll + chat side by side)
  // =====================================================================
  const openLayout = document.createElement("div");
  openLayout.id = "gcb-open-layout";

  // --- Doll Container ---
  const dollContainer = document.createElement("div");
  dollContainer.id = "gcb-doll-container";
  dollContainer.innerHTML = DOLL_SVG;

  // Helper for crisp geometric SVG icons (zero emoji glyphs, zero innerHTML)
  function createSvgIcon(paths, size) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    paths.forEach(([tag, attrs]) => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(attrs)) {
        el.setAttribute(k, v);
      }
      svg.appendChild(el);
    });
    return svg;
  }

  function createSpeakerIcon(enabled) {
    if (enabled) {
      return createSvgIcon(
        [
          ["polygon", { points: "11 5 6 9 2 9 2 15 6 15 11 19 11 5" }],
          ["path", { d: "M15.54 8.46a5 5 0 0 1 0 7.07" }],
          ["path", { d: "M19.07 4.93a10 10 0 0 1 0 14.14" }],
        ],
        15
      );
    }
    return createSvgIcon(
      [
        ["polygon", { points: "11 5 6 9 2 9 2 15 6 15 11 19 11 5" }],
        ["line", { x1: "23", y1: "9", x2: "17", y2: "15" }],
        ["line", { x1: "17", y1: "9", x2: "23", y2: "15" }],
      ],
      15
    );
  }

  function createMicIcon(listening) {
    if (listening) {
      return createSvgIcon(
        [["rect", { x: "6", y: "6", width: "12", height: "12", rx: "2", fill: "currentColor" }]],
        15
      );
    }
    return createSvgIcon(
      [
        ["path", { d: "M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" }],
        ["path", { d: "M19 10v2a7 7 0 0 1-14 0v-2" }],
        ["line", { x1: "12", y1: "19", x2: "12", y2: "23" }],
        ["line", { x1: "8", y1: "23", x2: "16", y2: "23" }],
      ],
      16
    );
  }

  function createBotAvatar() {
    const avatar = document.createElement("div");
    avatar.className = "gcb-avatar";
    avatar.appendChild(
      createSvgIcon(
        [
          ["rect", { x: "3", y: "8", width: "18", height: "12", rx: "3" }],
          ["path", { d: "M12 4v4" }],
          ["circle", { cx: "9", cy: "14", r: "1", fill: "currentColor" }],
          ["circle", { cx: "15", cy: "14", r: "1", fill: "currentColor" }],
        ],
        15
      )
    );
    return avatar;
  }

  // Speech bubble above doll
  const dollSpeech = document.createElement("div");
  dollSpeech.id = "gcb-doll-speech";
  const speechDot = document.createElement("span");
  speechDot.className = "gcb-speech-dot";
  const speechLabel = document.createElement("span");
  speechLabel.textContent = "Speaking...";
  dollSpeech.appendChild(speechDot);
  dollSpeech.appendChild(speechLabel);
  dollContainer.appendChild(dollSpeech);

  // --- Chat Window ---
  const chatWindow = document.createElement("div");
  chatWindow.id = "gcb-chat-window";

  // Header
  const header = document.createElement("div");
  header.id = "gcb-header";

  const headerLeft = document.createElement("div");
  const headerTitle = document.createElement("div");
  headerTitle.className = "gcb-header-title";
  headerTitle.textContent = TITLE;

  const headerStatus = document.createElement("div");
  headerStatus.className = "gcb-header-status";
  const dot = document.createElement("span");
  dot.className = "gcb-dot";
  const statusText = document.createElement("span");
  statusText.textContent = "AI Assistant";

  headerStatus.appendChild(dot);
  headerStatus.appendChild(statusText);
  headerLeft.appendChild(headerTitle);
  headerLeft.appendChild(headerStatus);

  const headerRight = document.createElement("div");
  headerRight.style.display = "flex";
  headerRight.style.alignItems = "center";

  // Speaker toggle button
  const speakerBtn = document.createElement("button");
  speakerBtn.id = "gcb-speaker-btn";
  speakerBtn.setAttribute("aria-label", "Toggle speech");
  speakerBtn.appendChild(createSpeakerIcon(true));

  const closeBtn = document.createElement("button");
  closeBtn.id = "gcb-close-btn";
  closeBtn.setAttribute("aria-label", "Close chat");
  closeBtn.appendChild(
    createSvgIcon(
      [
        ["line", { x1: "18", y1: "6", x2: "6", y2: "18" }],
        ["line", { x1: "6", y1: "6", x2: "18", y2: "18" }],
      ],
      14
    )
  );

  headerRight.appendChild(speakerBtn);
  headerRight.appendChild(closeBtn);

  header.appendChild(headerLeft);
  header.appendChild(headerRight);

  // Messages Area
  const messagesDiv = document.createElement("div");
  messagesDiv.id = "gcb-messages";

  // Greeting
  const greetRow = document.createElement("div");
  greetRow.className = "gcb-msg-row bot";
  const greetAvatar = createBotAvatar();
  const greetBubble = document.createElement("div");
  greetBubble.className = "gcb-msg bot";
  greetBubble.textContent = "Hello! How can I help you today?";
  greetRow.appendChild(greetAvatar);
  greetRow.appendChild(greetBubble);
  messagesDiv.appendChild(greetRow);

  // Queued follow-up questions (displayed safely with textContent)
  const queueContainerEl = document.createElement("div");
  queueContainerEl.id = "gcb-queue-container";
  queueContainerEl.setAttribute("role", "status");
  queueContainerEl.setAttribute("aria-live", "polite");

  // Voice status banner (transient, never persisted)
  const voiceStatusEl = document.createElement("div");
  voiceStatusEl.id = "gcb-voice-status";
  voiceStatusEl.setAttribute("role", "status");
  voiceStatusEl.setAttribute("aria-live", "polite");

  // Input Area
  const inputArea = document.createElement("div");
  inputArea.id = "gcb-input-area";

  const inputEl = document.createElement("textarea");
  inputEl.id = "gcb-input";
  inputEl.placeholder = "Ask a question...";
  inputEl.rows = 1;

  const micBtn = document.createElement("button");
  micBtn.id = "gcb-mic-btn";
  micBtn.type = "button";
  micBtn.setAttribute("aria-label", "Start voice input");
  micBtn.setAttribute("aria-pressed", "false");
  micBtn.title = "Speak your question";
  micBtn.appendChild(createMicIcon(false));

  const sendBtn = document.createElement("button");
  sendBtn.id = "gcb-send-btn";
  sendBtn.setAttribute("aria-label", "Send question");
  const sendSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  sendSvg.setAttribute("viewBox", "0 0 24 24");
  const sendPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
  sendPath.setAttribute("d", "M2.01 21L23 12 2.01 3 2 10l15 2-15 2z");
  sendSvg.appendChild(sendPath);
  sendBtn.appendChild(sendSvg);

  inputArea.appendChild(inputEl);
  inputArea.appendChild(micBtn);
  inputArea.appendChild(sendBtn);

  chatWindow.appendChild(header);
  chatWindow.appendChild(messagesDiv);
  chatWindow.appendChild(queueContainerEl);
  chatWindow.appendChild(voiceStatusEl);
  chatWindow.appendChild(inputArea);

  // Assemble open layout: doll on left, chat on right
  openLayout.appendChild(dollContainer);
  openLayout.appendChild(chatWindow);

  // Toggle Button
  const toggleBtn = document.createElement("button");
  toggleBtn.id = "gcb-toggle-btn";
  toggleBtn.setAttribute("aria-label", "Open chat assistant");
  const toggleSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  toggleSvg.setAttribute("viewBox", "0 0 24 24");
  const togglePath = document.createElementNS("http://www.w3.org/2000/svg", "path");
  togglePath.setAttribute(
    "d",
    "M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z"
  );
  toggleSvg.appendChild(togglePath);
  toggleBtn.appendChild(toggleSvg);

  container.appendChild(openLayout);
  container.appendChild(toggleBtn);
  shadow.appendChild(container);

  // =====================================================================
  //  DOLL ANIMATION ENGINE — Lip-sync visemes + eye blink
  // =====================================================================
  const dollSvgEl = dollContainer.querySelector("#medic-doll-svg");

  // All mouth viseme groups
  const mouthGroups = {
    smile: dollSvgEl.querySelector("#mouth-smile"),
    idle:  dollSvgEl.querySelector("#mouth-idle"),
    ah:    dollSvgEl.querySelector("#mouth-ah"),
    ee:    dollSvgEl.querySelector("#mouth-ee"),
    oh:    dollSvgEl.querySelector("#mouth-oh"),
    mbp:   dollSvgEl.querySelector("#mouth-mbp"),
  };

  // Eye elements
  const eyeRightOpen   = dollSvgEl.querySelector("#eye-right-open");
  const eyeRightClosed = dollSvgEl.querySelector("#eye-right-closed");
  const eyeLeftOpen    = dollSvgEl.querySelector("#eye-left-open");
  const eyeLeftClosed  = dollSvgEl.querySelector("#eye-left-closed");

  /**
   * Set a specific mouth viseme on the doll.
   * @param {"smile"|"idle"|"ah"|"ee"|"oh"|"mbp"} viseme
   */
  function setMouthViseme(viseme) {
    for (const [key, el] of Object.entries(mouthGroups)) {
      if (el) el.style.display = key === viseme ? "inline" : "none";
    }
  }

  /**
   * Blink eyes (close then reopen).
   */
  function blinkEyes() {
    if (eyeRightOpen) eyeRightOpen.style.display = "none";
    if (eyeRightClosed) eyeRightClosed.style.display = "inline";
    if (eyeLeftOpen) eyeLeftOpen.style.display = "none";
    if (eyeLeftClosed) eyeLeftClosed.style.display = "inline";

    setTimeout(() => {
      if (eyeRightOpen) eyeRightOpen.style.display = "inline";
      if (eyeRightClosed) eyeRightClosed.style.display = "none";
      if (eyeLeftOpen) eyeLeftOpen.style.display = "inline";
      if (eyeLeftClosed) eyeLeftClosed.style.display = "none";
    }, 150);
  }

  // Random blinking every 2–5 seconds
  let blinkInterval = null;
  function startBlinking() {
    if (blinkInterval) return;
    const doBlink = () => {
      blinkEyes();
      blinkInterval = setTimeout(doBlink, 2000 + Math.random() * 3000);
    };
    blinkInterval = setTimeout(doBlink, 1500);
  }

  // =====================================================================
  //  TEXT-TO-SPEECH + LIP-SYNC ENGINE
  // =====================================================================
  let ttsEnabled = true;
  let currentUtterance = null;
  let lipSyncTimer = null;

  /**
   * Map a character to a viseme for simple phoneme approximation.
   */
  function charToViseme(ch) {
    ch = ch.toLowerCase();
    if ("aáàäâ".includes(ch)) return "ah";
    if ("eéèëêiíìïî".includes(ch)) return "ee";
    if ("oóòöôuúùüû".includes(ch)) return "oh";
    if ("mbp".includes(ch)) return "mbp";
    if (".,;:!? \t\n\r".includes(ch)) return "idle";
    // All other consonants get a slight opening
    return "ah";
  }

  /**
   * Run lip-sync animation for a string of text over a given duration.
   * Cycles visemes at ~90ms per character for a natural speaking pace.
   */
  function startLipSync(text, durationMs) {
    stopLipSync();

    const chars = text.replace(/\s+/g, " ").split("");
    const totalChars = chars.length;
    if (totalChars === 0) return;

    // Calculate time per character — min 60ms, max 120ms
    const msPerChar = Math.max(60, Math.min(120, durationMs / totalChars));
    let idx = 0;

    dollContainer.classList.add("speaking");
    dollSpeech.classList.remove("listening");
    speechLabel.textContent = "Speaking...";
    dollSpeech.classList.add("show");

    function tick() {
      if (idx >= totalChars) {
        // Keep cycling visemes smoothly until speech is completed (stopped by utterance.onend)
        idx = 0;
      }

      const ch = chars[idx];
      const viseme = charToViseme(ch);
      setMouthViseme(viseme);

      // Occasional blink while speaking
      if (Math.random() < 0.03) blinkEyes();

      idx++;
      lipSyncTimer = setTimeout(tick, msPerChar);
    }

    tick();
  }

  function stopLipSync() {
    if (lipSyncTimer) {
      clearTimeout(lipSyncTimer);
      lipSyncTimer = null;
    }
    setMouthViseme("smile");
    dollContainer.classList.remove("speaking");
    dollSpeech.classList.remove("show");
    dollSpeech.classList.remove("listening");
  }

  /**
   * Clean markdown and raw URLs from text so speech synthesis sounds natural and sweet.
   */
  function cleanTextForSpeech(text) {
    if (!text) return "";
    return text
      // Replace markdown links with their readable label [text](url) -> text
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      // Replace raw web URLs so speech doesn't spell out "h-t-t-p-s..."
      .replace(/https?:\/\/\S+/gi, "link provided")
      // Remove markdown formatting characters
      .replace(/[*_#`~]/g, "")
      // Convert rupee symbol to natural word
      .replace(/₹\s?/g, " rupees ")
      // Clean up punctuation and bullets
      .replace(/[-–—]+/g, ", ")
      .replace(/\s+/g, " ")
      .trim();
  }

  /**
   * Pick a sweet, pleasant female voice across Chrome, Edge, Windows, Safari & Android.
   */
  function getSweetVoice() {
    if (!window.speechSynthesis) return null;
    const voices = window.speechSynthesis.getVoices();
    if (!voices || voices.length === 0) return null;

    // 1. Premium natural female voices (Microsoft Jenny, Aria, Sonia)
    const naturalFemale = voices.find(
      (v) =>
        v.lang.startsWith("en") &&
        (v.name.includes("Jenny") || v.name.includes("Aria") || v.name.includes("Sonia") || v.name.includes("Michelle"))
    );
    if (naturalFemale) return naturalFemale;

    // 2. Google Natural Female voices (Google UK English Female, Google US English)
    const googleFemale = voices.find(
      (v) =>
        v.lang.startsWith("en") &&
        v.name.toLowerCase().includes("google") &&
        (v.name.toLowerCase().includes("female") || !v.name.toLowerCase().includes("male"))
    );
    if (googleFemale) return googleFemale;

    // 3. Apple/Safari sweet voices (Samantha, Victoria, Karen, Serena, Tessa)
    const appleFemale = voices.find(
      (v) =>
        v.lang.startsWith("en") &&
        (v.name.includes("Samantha") || v.name.includes("Victoria") || v.name.includes("Karen") || v.name.includes("Serena") || v.name.includes("Tessa"))
    );
    if (appleFemale) return appleFemale;

    // 4. Any English voice identified as female / natural
    const anyFemale = voices.find(
      (v) =>
        v.lang.startsWith("en") &&
        (v.name.toLowerCase().includes("female") || v.name.toLowerCase().includes("woman") || v.name.toLowerCase().includes("zira")) &&
        !v.name.toLowerCase().includes("male")
    );
    if (anyFemale) return anyFemale;

    // 5. Any English voice that is NOT male
    const notMale = voices.find(
      (v) =>
        v.lang.startsWith("en") &&
        !v.name.toLowerCase().includes("male") &&
        !v.name.toLowerCase().includes("david") &&
        !v.name.toLowerCase().includes("george") &&
        !v.name.toLowerCase().includes("daniel") &&
        !v.name.toLowerCase().includes("mark")
    );
    if (notMale) return notMale;

    return voices.find((v) => v.lang.startsWith("en")) || voices[0];
  }

  /**
   * Speak text aloud with lip-sync animation on the doll.
   */
  function speakWithDoll(text) {
    if (!ttsEnabled) return;
    if (!window.speechSynthesis) return;

    // Cancel any ongoing speech
    stopSpeaking();

    const spokenText = cleanTextForSpeech(text);
    if (!spokenText) return;

    const utterance = new SpeechSynthesisUtterance(spokenText);
    // Sweet, cheerful, warm pitch & smooth rate
    utterance.rate = 0.98;
    utterance.pitch = 1.15;
    utterance.volume = 1.0;

    const preferred = getSweetVoice();
    if (preferred) utterance.voice = preferred;

    currentUtterance = utterance;

    // Estimate duration for lip-sync pacing (~85ms per character)
    const estimatedDuration = spokenText.length * 85;

    utterance.onstart = () => {
      if (currentUtterance !== utterance) return;
      startLipSync(spokenText, estimatedDuration);
    };

    utterance.onend = () => {
      if (currentUtterance !== utterance) return;
      stopLipSync();
      currentUtterance = null;
    };

    utterance.onerror = () => {
      if (currentUtterance !== utterance) return;
      stopLipSync();
      currentUtterance = null;
    };

    window.speechSynthesis.speak(utterance);
  }

  /**
   * Stop any ongoing speech and reset doll.
   */
  function stopSpeaking() {
    currentUtterance = null;
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    stopLipSync();
  }

  // Load voices (some browsers load them asynchronously)
  if (window.speechSynthesis) {
    window.speechSynthesis.getVoices();
    window.speechSynthesis.onvoiceschanged = () => {
      window.speechSynthesis.getVoices();
    };
  }

  // --- Speaker toggle ---
  speakerBtn.addEventListener("click", () => {
    ttsEnabled = !ttsEnabled;
    speakerBtn.textContent = "";
    speakerBtn.appendChild(createSpeakerIcon(ttsEnabled));
    if (!ttsEnabled) stopSpeaking();
  });

  // --- Start blinking when layout becomes visible ---
  startBlinking();

  // =====================================================================
  //  SPEECH-TO-TEXT (VOICE INPUT) ENGINE
  // =====================================================================
  const SpeechRecognitionCtor =
    window.SpeechRecognition || window.webkitSpeechRecognition || null;

  if (!SpeechRecognitionCtor) {
    micBtn.classList.add("unsupported");
    micBtn.title = "Voice input is not supported in this browser";
  }

  let recognition = null;
  let isListening = false;
  let voiceSessionId = 0;
  let voiceBaseText = "";
  let voiceFinalText = "";
  let voiceStatusTimer = null;

  function resizeInput() {
    inputEl.style.height = "auto";
    inputEl.style.height = `${Math.min(inputEl.scrollHeight, 112)}px`;
  }

  function joinTranscript(base, addition) {
    if (!addition) return base;
    if (!base) return addition.replace(/^\s+/, "");
    if (/\s$/.test(base) || /^\s/.test(addition)) return base + addition;
    return `${base} ${addition}`;
  }

  function clearVoiceStatus() {
    if (voiceStatusTimer) {
      clearTimeout(voiceStatusTimer);
      voiceStatusTimer = null;
    }
    voiceStatusEl.classList.remove("show", "listening", "error");
    voiceStatusEl.textContent = "";
  }

  function showVoiceStatus(message, type) {
    if (voiceStatusTimer) {
      clearTimeout(voiceStatusTimer);
      voiceStatusTimer = null;
    }
    voiceStatusEl.textContent = "";
    voiceStatusEl.classList.remove("listening", "error");

    if (type === "listening") {
      const pulseDot = document.createElement("span");
      pulseDot.className = "gcb-voice-status-dot";
      voiceStatusEl.appendChild(pulseDot);
    }

    const msgSpan = document.createElement("span");
    msgSpan.textContent = message;
    voiceStatusEl.appendChild(msgSpan);
    voiceStatusEl.classList.add("show", type);

    if (type === "error") {
      voiceStatusTimer = setTimeout(() => {
        clearVoiceStatus();
      }, 4500);
    }
  }

  function updateMicUI(listening) {
    micBtn.classList.toggle("listening", listening);
    micBtn.setAttribute("aria-pressed", listening ? "true" : "false");
    micBtn.setAttribute("aria-label", listening ? "Stop voice input" : "Start voice input");
    micBtn.title = listening ? "Stop listening" : SpeechRecognitionCtor
      ? "Speak your question"
      : "Voice input is not supported in this browser";
    micBtn.textContent = "";
    micBtn.appendChild(createMicIcon(listening));

    if (listening) {
      speechLabel.textContent = "Listening...";
      dollSpeech.classList.add("show", "listening");
      setMouthViseme("idle");
    } else if (!currentUtterance) {
      dollSpeech.classList.remove("show", "listening");
      speechLabel.textContent = "Speaking...";
      setMouthViseme("smile");
    }
  }

  function stopVoiceInput(options) {
    const abort = Boolean(options && options.abort);
    voiceSessionId += 1;
    isListening = false;

    const activeRec = recognition;
    recognition = null;
    if (activeRec) {
      try {
        if (abort && typeof activeRec.abort === "function") {
          activeRec.abort();
        } else if (typeof activeRec.stop === "function") {
          activeRec.stop();
        }
      } catch (_) {
        /* ignore stop errors when already inactive */
      }
    }

    updateMicUI(false);
    if (voiceStatusEl.classList.contains("listening")) {
      clearVoiceStatus();
    }
  }

  function mapSpeechError(code) {
    switch (code) {
      case "not-allowed":
      case "service-not-allowed":
        return "Microphone permission denied. Allow mic access in your browser.";
      case "audio-capture":
        return "No microphone found. Check your audio input device.";
      case "no-speech":
        return "No speech detected. Please try again.";
      case "network":
        return "Speech recognition network error. Please try again.";
      default:
        return "Voice input failed. Please try again.";
    }
  }

  function startVoiceInput() {
    if (!SpeechRecognitionCtor) {
      showVoiceStatus(
        "Voice input is not supported in this browser. Try Chrome, Edge, or Safari.",
        "error"
      );
      return;
    }

    stopSpeaking();
    clearVoiceStatus();

    const sessionId = ++voiceSessionId;
    voiceBaseText = inputEl.value;
    voiceFinalText = "";

    const rec = new SpeechRecognitionCtor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = navigator.language || "en-US";

    rec.onresult = (event) => {
      if (sessionId !== voiceSessionId) return;

      let interimText = "";
      const startIndex = typeof event.resultIndex === "number" ? event.resultIndex : 0;
      for (let i = startIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const transcript = result && result[0] ? result[0].transcript : "";
        if (!transcript) continue;
        if (result.isFinal) {
          voiceFinalText = joinTranscript(voiceFinalText, transcript);
        } else {
          interimText = joinTranscript(interimText, transcript);
        }
      }

      const spoken = joinTranscript(voiceFinalText, interimText);
      inputEl.value = joinTranscript(voiceBaseText, spoken);
      resizeInput();
      inputEl.scrollTop = inputEl.scrollHeight;
    };

    rec.onerror = (event) => {
      if (sessionId !== voiceSessionId) return;
      const errCode = event && event.error ? event.error : "";
      isListening = false;
      recognition = null;
      voiceSessionId += 1;
      updateMicUI(false);
      if (voiceStatusEl.classList.contains("listening")) {
        clearVoiceStatus();
      }
      if (errCode !== "aborted") {
        showVoiceStatus(mapSpeechError(errCode), "error");
      }
    };

    rec.onend = () => {
      if (sessionId !== voiceSessionId) return;
      isListening = false;
      recognition = null;
      voiceSessionId += 1;
      updateMicUI(false);
      if (voiceStatusEl.classList.contains("listening")) {
        clearVoiceStatus();
      }
      inputEl.focus();
    };

    recognition = rec;
    isListening = true;
    updateMicUI(true);
    showVoiceStatus("Listening... Speak your question", "listening");

    try {
      rec.start();
    } catch (_) {
      stopVoiceInput({ abort: true });
      showVoiceStatus("Could not start microphone. Please try again.", "error");
    }
  }

  micBtn.addEventListener("click", () => {
    if (isListening) {
      stopVoiceInput();
    } else {
      startVoiceInput();
    }
  });

  // =====================================================================
  //  SESSION STORAGE — persist chat messages across open/close & navigation
  // =====================================================================
  const STORAGE_KEY = "gcb_chat_messages";

  /** Save current messages to sessionStorage as plain text (never raw HTML) */
  function saveMessages() {
    if (!PERSIST_CHAT) return;
    try {
      const rows = messagesDiv.querySelectorAll(".gcb-msg-row");
      const msgs = [];
      rows.forEach((row) => {
        const bubble = row.querySelector(".gcb-msg");
        if (!bubble) return;
        const role = row.classList.contains("user") ? "user" : "bot";
        msgs.push({
          role,
          text: bubble.dataset.rawText ?? bubble.textContent ?? "",
        });
      });
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(msgs));
    } catch (_) {
      /* storage full or unavailable — silent */
    }
  }

  /** Restore messages from sessionStorage (runs once on load) */
  function restoreMessages() {
    if (!PERSIST_CHAT) return;
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const msgs = JSON.parse(raw);
      if (!Array.isArray(msgs) || msgs.length === 0) return;

      // Clear the default greeting since saved history replaces it
      messagesDiv.replaceChildren();

      msgs.forEach((item) => {
        if (!item || typeof item.text !== "string") return;
        const role = item.role === "user" ? "user" : "bot";
        const row = document.createElement("div");
        row.className = `gcb-msg-row ${role}`;

        const bubble = document.createElement("div");
        bubble.className = `gcb-msg ${role}`;
        bubble.dataset.rawText = item.text;

        if (role === "bot") {
          renderBotMessageContent(bubble, item.text);
          const avatar = createBotAvatar();
          row.appendChild(avatar);
          row.appendChild(bubble);
        } else {
          bubble.textContent = item.text;
          row.appendChild(bubble);
        }

        messagesDiv.appendChild(row);
      });

      scrollToBottom();
    } catch (_) {
      /* corrupt data — start fresh */
    }
  }

  // Restore previous chat on load
  restoreMessages();

  // =====================================================================
  //  EVENT LISTENERS
  // =====================================================================
  toggleBtn.addEventListener("click", () => {
    openLayout.classList.toggle("open");
    if (openLayout.classList.contains("open")) {
      inputEl.focus();
      scrollToBottom();
    } else {
      stopVoiceInput({ abort: true });
      stopSpeaking();
    }
  });

  closeBtn.addEventListener("click", () => {
    openLayout.classList.remove("open");
    stopVoiceInput({ abort: true });
    stopSpeaking();
  });

  // =====================================================================
  //  SEND MESSAGE & FIFO QUERY QUEUE
  // =====================================================================
  let isSending = false;
  let nextQueueId = 1;
  const messageQueue = [];

  function renderQueue() {
    queueContainerEl.replaceChildren();
    if (messageQueue.length === 0) {
      queueContainerEl.classList.remove("show");
      return;
    }

    const headerEl = document.createElement("div");
    headerEl.className = "gcb-queue-header";
    const countSpan = document.createElement("span");
    countSpan.textContent = `Queued (${messageQueue.length})`;
    const hintSpan = document.createElement("span");
    hintSpan.className = "gcb-queue-hint";
    hintSpan.textContent = "Sends automatically in order";
    headerEl.appendChild(countSpan);
    headerEl.appendChild(hintSpan);

    const listEl = document.createElement("div");
    listEl.className = "gcb-queue-list";

    messageQueue.forEach((item, idx) => {
      const row = document.createElement("div");
      row.className = "gcb-queue-item";

      const left = document.createElement("div");
      left.className = "gcb-queue-item-left";
      const num = document.createElement("span");
      num.className = "gcb-queue-index";
      num.textContent = `#${idx + 1}`;
      const textEl = document.createElement("span");
      textEl.className = "gcb-queue-text";
      textEl.textContent = item.text;
      left.appendChild(num);
      left.appendChild(textEl);

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "gcb-queue-remove";
      removeBtn.setAttribute("aria-label", `Remove queued question: ${item.text}`);
      removeBtn.textContent = "\u00d7";
      removeBtn.addEventListener("click", () => {
        const pos = messageQueue.findIndex((q) => q.id === item.id);
        if (pos !== -1) {
          messageQueue.splice(pos, 1);
          renderQueue();
        }
      });

      row.appendChild(left);
      row.appendChild(removeBtn);
      listEl.appendChild(row);
    });

    queueContainerEl.appendChild(headerEl);
    queueContainerEl.appendChild(listEl);
    queueContainerEl.classList.add("show");
  }

  function updateSendingInputState(busy) {
    sendBtn.setAttribute("aria-label", busy ? "Queue question" : "Send question");
    sendBtn.title = busy ? "Queue question" : "Send question";
    inputEl.placeholder = busy ? "Ask a follow-up (queued)..." : "Ask a question...";
  }

  function getConversationHistory() {
    const history = [];
    const rows = messagesDiv.querySelectorAll(".gcb-msg-row");
    rows.forEach((row) => {
      if (row.id === "gcb-typing-indicator") return;
      const bubble = row.querySelector(".gcb-msg");
      if (!bubble) return;
      const text = (bubble.textContent || "").trim();
      if (!text) return;
      const isUser = row.classList.contains("user");
      if (!isUser && (text === "Hello! How can I help you today?" || text.startsWith("Error:"))) {
        return;
      }
      history.push({
        role: isUser ? "user" : "assistant",
        content: text.slice(0, 4000),
      });
    });
    return history.slice(-6);
  }

  async function executeChatQuery(query) {
    const history = getConversationHistory();
    addMessage(query, "user");

    // Typing indicator
    const typingRow = document.createElement("div");
    typingRow.className = "gcb-msg-row bot";
    typingRow.id = "gcb-typing-indicator";
    const typingAvatar = createBotAvatar();
    const typingDots = document.createElement("div");
    typingDots.className = "gcb-typing";
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));
    typingRow.appendChild(typingAvatar);
    typingRow.appendChild(typingDots);
    messagesDiv.appendChild(typingRow);
    scrollToBottom();

    // Set doll to "thinking" face — idle mouth, occasional blink (no speaking animation yet)
    setMouthViseme("idle");

    try {
      const payload = {
        query,
        ...(KB_ID ? { kb_id: KB_ID } : {}),
        ...(history.length > 0 ? { history } : {}),
      };
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Widget-Key": WIDGET_KEY,
        },
        body: JSON.stringify(payload),
      });

      const typingEl = shadow.getElementById("gcb-typing-indicator");
      if (typingEl) typingEl.remove();

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      addMessage(data.answer, "bot");

      // Speak the response with the doll (starts animating on speech start, stops when speech finishes)
      speakWithDoll(data.answer);
    } catch (err) {
      const typingEl = shadow.getElementById("gcb-typing-indicator");
      if (typingEl) typingEl.remove();
      addMessage(`Error: ${err.message}`, "bot");
      setMouthViseme("smile");
    }
  }

  async function drainMessageQueue(initialQuery) {
    isSending = true;
    updateSendingInputState(true);
    let nextQuery = initialQuery;
    try {
      while (typeof nextQuery === "string") {
        await executeChatQuery(nextQuery);
        const queuedItem = messageQueue.shift();
        renderQueue();
        nextQuery = queuedItem ? queuedItem.text : null;
      }
    } finally {
      isSending = false;
      updateSendingInputState(false);
      inputEl.focus();
    }
  }

  function sendMessage() {
    const query = inputEl.value.trim();
    if (!query) return;

    if (isListening) {
      stopVoiceInput({ abort: true });
    }
    clearVoiceStatus();
    inputEl.value = "";
    resizeInput();

    if (isSending) {
      messageQueue.push({ id: nextQueueId++, text: query });
      renderQueue();
      inputEl.focus();
      return;
    }

    stopSpeaking();
    void drainMessageQueue(query);
  }

  function isSafeHttpUrl(rawUrl) {
    if (!ALLOW_LINKS) return false;
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
      if (parsed.username || parsed.password) return false;
      return true;
    } catch (_) {
      return false;
    }
  }

  function appendFormattedInline(parent, text) {
    const tokenRe = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<,)]+)|\*\*([^*]+?)\*\*|__([^_]+?)__|(?<!\w)\*([^*]+?)\*(?!\w)|(?<!\w)_([^_]+?)_(?!\w)/g;
    let lastIndex = 0;
    let match;
    while ((match = tokenRe.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      if (match[1] !== undefined && match[2] !== undefined) {
        if (isSafeHttpUrl(match[2])) {
          const a = document.createElement("a");
          a.href = match[2];
          a.target = "_blank";
          a.rel = "noopener noreferrer nofollow ugc";
          a.textContent = match[1];
          parent.appendChild(a);
        } else {
          parent.appendChild(document.createTextNode(match[0]));
        }
      } else if (match[3] !== undefined) {
        if (isSafeHttpUrl(match[3])) {
          const a = document.createElement("a");
          a.href = match[3];
          a.target = "_blank";
          a.rel = "noopener noreferrer nofollow ugc";
          a.textContent = match[3];
          parent.appendChild(a);
        } else {
          parent.appendChild(document.createTextNode(match[0]));
        }
      } else if (match[4] !== undefined || match[5] !== undefined) {
        const strong = document.createElement("strong");
        strong.textContent = match[4] !== undefined ? match[4] : match[5];
        parent.appendChild(strong);
      } else if (match[6] !== undefined || match[7] !== undefined) {
        const em = document.createElement("em");
        em.textContent = match[6] !== undefined ? match[6] : match[7];
        parent.appendChild(em);
      }
      lastIndex = tokenRe.lastIndex;
    }
    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  /**
   * Render light markdown (bold, italic, links) using safe DOM nodes only (zero innerHTML).
   * User messages stay as plain textContent for XSS safety.
   */
  function renderBotMessageContent(container, text) {
    container.replaceChildren();
    const lines = String(text ?? "").split("\n");
    lines.forEach((line, idx) => {
      if (idx > 0) {
        container.appendChild(document.createElement("br"));
      }
      appendFormattedInline(container, line);
    });
  }

  function addMessage(text, role) {
    const safeRole = role === "user" ? "user" : "bot";
    const row = document.createElement("div");
    row.className = `gcb-msg-row ${safeRole}`;

    const bubble = document.createElement("div");
    bubble.className = `gcb-msg ${safeRole}`;
    bubble.dataset.rawText = String(text ?? "");

    if (safeRole === "bot") {
      // Render markdown for bot messages via safe DOM nodes (zero innerHTML)
      renderBotMessageContent(bubble, text);

      const avatar = createBotAvatar();
      row.appendChild(avatar);
      row.appendChild(bubble);
    } else {
      // User messages: plain text only (XSS safe)
      bubble.textContent = text;
      row.appendChild(bubble);
    }

    messagesDiv.appendChild(row);
    scrollToBottom();
    saveMessages();
  }

  function scrollToBottom() {
    messagesDiv.scrollTop = messagesDiv.scrollHeight;
  }

  sendBtn.addEventListener("click", sendMessage);
  inputEl.addEventListener("input", () => {
    if (isListening) {
      stopVoiceInput();
    }
    resizeInput();
    if (voiceStatusEl.classList.contains("error")) {
      clearVoiceStatus();
    }
  });
  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  // Load KB-configured bot heading (overrides script data-title when set in Settings)
  async function loadWidgetConfig() {
    if (!API_URL || !WIDGET_KEY) return;
    try {
      const qs = KB_ID ? `?kb_id=${encodeURIComponent(KB_ID)}` : "";
      const res = await fetch(`${API_URL}/widget/config${qs}`, {
        method: "GET",
        headers: {
          "X-Widget-Key": WIDGET_KEY,
        },
      });
      if (!res.ok) return;
      const cfg = await res.json();
      const configuredTitle =
        typeof cfg?.bot_title === "string" ? cfg.bot_title.trim() : "";
      if (configuredTitle) {
        headerTitle.textContent = configuredTitle;
      }
    } catch {
      // Silently keep fallback data-title when config fetch fails
    }
  }
  loadWidgetConfig();
})();
