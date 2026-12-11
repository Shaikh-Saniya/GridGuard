
export class MotorWebSocket {
  constructor(motorId, source, onMessage) {
    this.motorId = motorId;
    this.source = source;
    this.onMessage = onMessage;

    this.socket = null;
    this.reconnectTimer = null;
    this.closed = true;
    this.connecting = false;
  }

  connect() {
    // Prevent duplicate connections
    if (
      !this.closed &&
      (
        this.connecting ||
        this.socket?.readyState === WebSocket.OPEN ||
        this.socket?.readyState === WebSocket.CONNECTING
      )
    ) {
      return;
    }

    this.closed = false;
    this.connecting = true;

    // Use the environment variable defined in your .env
    const backendUrl =
      import.meta.env.VITE_BACKEND_URL ||
      'http://127.0.0.1:8001';

    let apiBase;

    try {
      apiBase = new URL(backendUrl, window.location.origin);
    } catch (error) {
      this.connecting = false;
      console.error('[Motor WS] Invalid backend URL:', error);
      return;
    }

    // Convert HTTP/HTTPS to WS/WSS
    const protocol =
      apiBase.protocol === 'https:' ? 'wss:' : 'ws:';

    const url =
      `${protocol}//${apiBase.host}/ws/motor` +
      `?motor_id=${encodeURIComponent(this.motorId)}` +
      `&source=${encodeURIComponent(this.source)}`;

    console.info('[Motor WS] Connecting:', url);

    const socket = new WebSocket(url);
    this.socket = socket;

    socket.onopen = () => {
      if (this.socket !== socket) return;

      this.connecting = false;

      console.info(
        `[Motor WS] Connected successfully: ${this.motorId}`
      );
    };

    socket.onmessage = (event) => {
      if (this.socket !== socket) return;

      try {
        const data = JSON.parse(event.data);

        console.debug('[Motor WS] Received:', data);

        if (typeof this.onMessage === 'function') {
          this.onMessage(data);
        }
      } catch (error) {
        console.error(
          '[Motor WS] Invalid JSON message:',
          error,
          event.data
        );
      }
    };

    socket.onerror = (error) => {
      console.error('[Motor WS] Connection error:', error);
    };

    socket.onclose = (event) => {
      if (this.socket !== socket) return;

      this.connecting = false;

      console.warn('[Motor WS] Connection closed:', {
        code: event.code,
        reason: event.reason,
        clean: event.wasClean
      });

      if (!this.closed) {
        console.info('[Motor WS] Reconnecting in 3 seconds...');

        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;

          if (!this.closed) {
            this.connect();
          }
        }, 3000);
      }
    };
  }

  disconnect() {
    this.closed = true;
    this.connecting = false;

    // Cancel pending reconnection
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    // Close active connection
    const socket = this.socket;
    this.socket = null;

    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;

      if (
        socket.readyState === WebSocket.OPEN ||
        socket.readyState === WebSocket.CONNECTING
      ) {
        socket.close(1000, 'Motor WebSocket disconnected');
      }
    }

    console.info('[Motor WS] Disconnected:', this.motorId);
  }
}
