export class Connection {
  private ws: WebSocket;
  onMessage: (msg: unknown) => void = () => {};
  onOpen: () => void = () => {};
  onClose: (event: CloseEvent) => void = () => {};
  onError: (e: Event) => void = () => {};

  constructor(url: string) {
    this.ws = new WebSocket(url);
    this.ws.onmessage = (ev) => {
      try {
        this.onMessage(JSON.parse(String(ev.data)));
      } catch {
        // ignore malformed frames
      }
    };
    this.ws.onopen = () => this.onOpen();
    this.ws.onclose = (event) => this.onClose(event);
    this.ws.onerror = (e) => this.onError(e);
  }

  send(obj: unknown): void {
    if (this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj));
    }
  }

  close(): void {
    try {
      this.ws.close();
    } catch {
      // ignore
    }
  }
}
