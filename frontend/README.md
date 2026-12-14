# SupportPilot-AI — Frontend Application

The frontend application for **SupportPilot-AI** is a modern, responsive single-page web application built with **React 18**, **TypeScript**, **Vite**, and **Tailwind CSS**.

---

## Key Features

- **Interactive Chat Interface:** Real-time customer support chat supporting markdown rendering, timestamps, and category badges.
- **Automatic Order ID Extraction:** Parses user input to detect order references (`ORD-XXXX`) and injects them into webhook payloads.
- **Session Management:** Create, switch, and clear chat history conversations locally.
- **Typing Indicator & Loading States:** Temporary UI loading states during asynchronous webhook communication.
- **Webhook Integration:** Direct connectivity with n8n workflow automation endpoints.

---

## Component Structure

```
frontend/src/
├── components/
│   ├── ChatArea.tsx         # Main chat message container & scrolling
│   ├── ChatInput.tsx        # Message input form & order reference handling
│   ├── MessageBubble.tsx    # Individual message formatting & category tags
│   ├── Sidebar.tsx          # Conversation history & system status ("Webhook Connected")
│   ├── TypingIndicator.tsx  # Animated loading indicator
│   └── WelcomeScreen.tsx    # Initial welcome cards & category prompts
├── services/
│   └── n8nService.ts        # API communication layer with n8n webhook
├── App.tsx                  # Application state & layout controller
├── index.css                # Tailwind CSS imports & global styles
├── main.tsx                 # React entry point
└── types.ts                 # TypeScript interfaces and type definitions
```

---

## Installation & Setup

1. Navigate to frontend directory:
   ```bash
   cd frontend
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Configure environment variables (`.env`):
   ```bash
   cp .env.example .env
   ```
   Set `VITE_API_BASE_URL` to your FastAPI backend origin (for example
   `http://localhost:8000`). The browser never receives n8n URLs or
   credentials; the backend owns that integration.
4. Run development server:
   ```bash
   npm run dev
   ```

---

## Production Build

Build for production:
```bash
npm run build
```
