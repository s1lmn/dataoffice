import '@fontsource-variable/manrope';
import './style.css';
export const metadata = {
  title: 'DataOffice · сверка и документы',
  description: 'Локальная рабочая область для проверки реестров и первичных документов.',
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ru">
      <body>{children}</body>
    </html>
  );
}
