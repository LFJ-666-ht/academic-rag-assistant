import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";

interface Props {
  children: ReactNode;
  title?: string;
}

interface State {
  error: Error | null;
}

/**
 * Keeps a failing lazily-loaded panel from blanking the whole workspace.
 * Rendering errors cannot be caught by try/catch, so an error boundary is the
 * only React-supported place to recover.
 */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("面板渲染失败", error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (error) {
      return (
        <div className="error-box" role="alert">
          <strong>{this.props.title ?? "该面板加载失败"}</strong>
          <p>{error.message}</p>
          <button className="text-button" onClick={() => this.setState({ error: null })}>
            重试
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}