import type { ReactNode } from 'react';
import { ImageOff } from 'lucide-react';

interface Props {
  title: string;
  message?: string;
  icon?: ReactNode;
  actions?: ReactNode;
}

export default function EmptyState({ title, message, icon, actions }: Props) {
  return (
    <div className="empty-state">
      <div className="empty-icon" aria-hidden="true">
        {icon ?? <ImageOff size={26} />}
      </div>
      <h3>{title}</h3>
      {message ? <p>{message}</p> : null}
      {actions ? <div className="empty-actions">{actions}</div> : null}
    </div>
  );
}
