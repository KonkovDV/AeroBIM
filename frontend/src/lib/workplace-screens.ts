/** Eight-screen information architecture for the review shell. */

export type WorkplaceScreenStatus = "partial" | "missing";

export type WorkplaceScreen = {
  id: string;
  title: string;
  status: WorkplaceScreenStatus;
  note: string;
};

export const WORKPLACE_SCREENS: WorkplaceScreen[] = [
  {
    id: "SCR-PROJECTS",
    title: "Проекты и комплекты",
    status: "partial",
    note: "Сохранённый список отчётов; выбор комплекта открывает рабочее место эксперта",
  },
  {
    id: "SCR-UPLOAD",
    title: "Загрузка комплекта",
    status: "partial",
    note: "Зона сброса и прогресс; закрытые форматы отклоняются до отправки",
  },
  {
    id: "SCR-RUN",
    title: "Прогон анализа",
    status: "partial",
    note: "Ожидание результата и группы проверок; подробный поток событий не показан",
  },
  {
    id: "SCR-EXPERT",
    title: "Рабочее место эксперта",
    status: "partial",
    note: "Три панели: замечания, лист и модель, карточка",
  },
  {
    id: "SCR-REMARK",
    title: "Карточка замечания",
    status: "partial",
    note: "Текст замечания и история решений; этаж и ось или «нет в индексе»",
  },
  {
    id: "SCR-EXPORT",
    title: "Отчёт и экспорт",
    status: "partial",
    note: "HTML, JSON, BCF; PDF — черновик покрытия; таблица Excel не выгружается",
  },
  {
    id: "SCR-DIFF",
    title: "Сравнение версий",
    status: "partial",
    note: "Сравнение двух отчётов; «не воспроизведено» ≠ исправлено",
  },
  {
    id: "SCR-USER",
    title: "Экран «Эффект»",
    status: "partial",
    note: "Карта возможностей, рамка приёмки и показатели разбора",
  },
];
