import {getLanguage} from './i18n';
import {languages} from './languages';

const labels = {
    linked:['Process overview','Карточка процесса','进程概览','Resumen del proceso','Prozessübersicht','Aperçu du processus'],
    via:['Saved rows with the same PID. Verify the name and lifetime before linking findings.','Строки с тем же PID. Сверьте имя и время жизни процесса.','相同 PID 的已保存行。请核对名称和生存时间。','Filas con el mismo PID. Comprueba el nombre y la duración del proceso.','Gleiche PID. Namen und Lebensdauer des Prozesses prüfen.','Même PID. Vérifiez le nom et la durée de vie du processus.'],
    ambiguous:['Multiple identities for this PID. Check each start time.','У этого PID разные имена или время запуска. Сверьте источники.','此 PID 可能被重复使用，请检查每个启动时间。','Hay varias identidades para este PID. Revisa las horas de inicio.','Mehrere Identitäten für diese PID. Startzeiten prüfen.','Plusieurs identités pour ce PID. Vérifiez les heures de démarrage.'],
    outside:['Outside observed lifetime','Вне известного времени жизни','超出观测到的生存时间','Fuera del intervalo observado','Außerhalb der beobachteten Laufzeit','Hors de la durée observée'],
    children:['Children','Дочерние процессы','子进程','Procesos hijo','Kindprozesse','Processus enfants'],
    timeline:['Open in Timeline','Открыть на шкале','在时间线中打开','Abrir cronología','In Zeitleiste öffnen','Ouvrir la chronologie'],
    empty:['No matching plugin rows yet','В результатах плагинов совпадений пока нет','未找到匹配行','Sin filas coincidentes','Keine passenden Zeilen','Aucune ligne correspondante'],
    wait:['Loading saved results…','Загружаем результаты…','正在加载结果…','Cargando resultados…','Ergebnisse werden geladen…','Chargement des résultats…'],
    fetch:['Could not load results','Не удалось загрузить результаты','无法加载结果','No se pudieron cargar los resultados','Laden fehlgeschlagen','Échec du chargement'],
    manual:['Linux selected manually. Kernel version unconfirmed.','Linux выбран вручную. Версия ядра не подтверждена.','手动选择了 Linux，尚未确认内核版本。','Linux seleccionado manualmente. Versión del kernel sin confirmar.','Linux manuell ausgewählt. Kernelversion nicht bestätigt.','Linux sélectionné manuellement. Version du noyau non confirmée.'],
    reopen:['Reopen and verify','Открыть заново и проверить','重新打开并验证','Reabrir y verificar','Erneut öffnen und prüfen','Rouvrir et vérifier'],
    log:['Open Info log','Открыть журнал Info','打开 Info 日志','Abrir registro de Info','Info-Protokoll öffnen','Ouvrir le journal Info'],
    scanned:['Rows checked','Проверено строк','已检查行数','Filas revisadas','Geprüfte Zeilen','Lignes vérifiées'],
    stop:['Pause','Приостановить','暂停','Pausar','Pause','Pause'],
    resume:['Resume','Продолжить','继续','Continuar','Fortsetzen','Reprendre'],
} as const;
export function label(key:keyof typeof labels){
    return labels[key][languages.findIndex(l=>l.code===getLanguage())] ?? labels[key][0];
}
