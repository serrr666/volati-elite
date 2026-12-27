import type {Language} from './languages';

const en = {
    plugins: 'All plugin runs', selected: 'Selected runs', sources: 'Sources', group: 'Group duplicates',
    date: 'Time range', start: 'From', end: 'To', invalid: 'The start must be before or equal to the end.',
    context: 'Show surrounding events', back: 'Back to filters', minute: 'min', activity: 'Activity',
    pid: 'Exact process ID', digits: 'Enter a PID using up to 10 digits.', time: 'Event time',
};
export const timelineLabels: Record<Language, typeof en> = {
    en,
    ru: {
        plugins: 'Все запуски плагинов', selected: 'Выбранные запуски', sources: 'Источники', group: 'Объединять повторы',
        date: 'Период', start: 'С', end: 'По', invalid: 'Начало периода не может быть позже его конца.',
        context: 'Показать события рядом', back: 'Вернуться к фильтрам', minute: 'мин', activity: 'Активность',
        pid: 'Точный PID процесса', digits: 'Введите PID из 1–10 цифр.', time: 'Время события',
    },
    'zh-CN': {
        plugins: '所有插件运行', selected: '所选运行', sources: '来源', group: '合并重复事件',
        date: '时间范围', start: '开始', end: '结束', invalid: '开始时间不能晚于结束时间。',
        context: '显示前后事件', back: '返回筛选结果', minute: '分钟', activity: '活动',
        pid: '精确匹配进程 ID', digits: '请输入不超过 10 位数字的 PID。', time: '事件时间',
    },
    es: {
        plugins: 'Todas las ejecuciones de plugins', selected: 'Ejecuciones seleccionadas', sources: 'Fuentes', group: 'Agrupar duplicados',
        date: 'Intervalo', start: 'Desde', end: 'Hasta', invalid: 'El inicio no puede ser posterior al fin.',
        context: 'Mostrar eventos cercanos', back: 'Volver a los filtros', minute: 'min', activity: 'Actividad',
        pid: 'ID de proceso exacto', digits: 'Introduce un PID de hasta 10 dígitos.', time: 'Hora del evento',
    },
    de: {
        plugins: 'Alle Plugin-Läufe', selected: 'Ausgewählte Läufe', sources: 'Quellen', group: 'Duplikate bündeln',
        date: 'Zeitraum', start: 'Von', end: 'Bis', invalid: 'Der Beginn darf nicht nach dem Ende liegen.',
        context: 'Ereignisse im Umfeld anzeigen', back: 'Zurück zu den Filtern', minute: 'Min.', activity: 'Aktivität',
        pid: 'Exakte Prozess-ID', digits: 'Gib eine PID mit bis zu 10 Ziffern ein.', time: 'Ereigniszeit',
    },
    fr: {
        plugins: 'Toutes les exécutions de plugins', selected: 'Exécutions choisies', sources: 'Sources', group: 'Regrouper les doublons',
        date: 'Période', start: 'Du', end: 'Au', invalid: 'Le début ne peut pas être postérieur à la fin.',
        context: 'Voir les événements proches', back: 'Revenir aux filtres', minute: 'min', activity: 'Activité',
        pid: 'ID de processus exact', digits: 'Saisissez un PID de 10 chiffres maximum.', time: 'Heure de l’événement',
    },
};
