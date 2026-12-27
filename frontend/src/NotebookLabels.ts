import {getLanguage} from './i18n';
import type {Language} from './languages';

const column:Record<Language,number>={en:0,ru:1,'zh-CN':2,es:3,de:4,fr:5};
const labels={
    more:['Show more','Показать ещё','显示更多','Mostrar más','Mehr anzeigen','Afficher plus'],
    tags:['Tags','Теги','标签','Etiquetas','Tags','Étiquettes'],
    hint:['Separate tags with commas','Теги через запятую','用逗号分隔标签','Separe las etiquetas con comas','Tags mit Komma trennen','Séparez les étiquettes par des virgules'],
    invalid:['Use up to 32 tags of 48 characters each. Use letters, numbers, /, _ and -.',
        'До 32 тегов по 48 символов. Используйте буквы, цифры, /, _ и -.',
        '最多 32 个标签，每个最长 48 个字符。可用字母、数字、/、_ 和 -。',
        'Hasta 32 etiquetas de 48 caracteres. Use letras, números, /, _ y -.',
        'Bis zu 32 Tags mit je 48 Zeichen. Buchstaben, Ziffern, /, _ und - sind zulässig.',
        'Jusqu’à 32 étiquettes de 48 caractères. Utilisez des lettres, des chiffres, /, _ et -.'],
    color:['Label color','Цвет метки','标签颜色','Color de etiqueta','Markierungsfarbe','Couleur du repère'],
    '':['No color','Без цвета','无颜色','Sin color','Keine Farbe','Sans couleur'],
    red:['Red','Красный','红色','Rojo','Rot','Rouge'],
    amber:['Amber','Янтарный','琥珀色','Ámbar','Bernstein','Ambre'],
    green:['Green','Зелёный','绿色','Verde','Grün','Vert'],
    blue:['Blue','Синий','蓝色','Azul','Blau','Bleu'],
    violet:['Violet','Фиолетовый','紫色','Violeta','Violett','Violet'],
    pin:['Pin observation','Закрепить наблюдение','置顶发现','Fijar observación','Beobachtung anheften','Épingler l’observation'],
    unpin:['Unpin observation','Открепить наблюдение','取消置顶','Desfijar observación','Beobachtung lösen','Détacher l’observation'],
    pinned:['Pinned','Закреплённые','已置顶','Fijadas','Angeheftet','Épinglées'],
    insert:['Link to observation','Ссылка на наблюдение','链接至发现','Enlazar observación','Beobachtung verlinken','Lier une observation'],
    full:['No room for the link','Недостаточно места для ссылки','空间不足，无法插入链接','No hay espacio para el enlace','Kein Platz für den Link','Espace insuffisant pour le lien'],
    draft:['Draft saved','Черновик сохранён','草稿已保存','Borrador guardado','Entwurf gespeichert','Brouillon enregistré'],
    restored:['Draft restored','Черновик восстановлен','草稿已恢复','Borrador recuperado','Entwurf wiederhergestellt','Brouillon restauré'],
    discard:['Discard draft','Сбросить черновик','放弃草稿','Descartar borrador','Entwurf verwerfen','Supprimer le brouillon'],
    markdown:['Export case to Markdown for Obsidian','Экспорт кейса в Markdown для Obsidian','将案件导出为 Obsidian Markdown','Exportar el caso a Markdown para Obsidian','Fall als Markdown für Obsidian exportieren','Exporter le dossier en Markdown pour Obsidian'],
} satisfies Record<string,[string,string,string,string,string,string]>;

export const label=(key:keyof typeof labels)=>labels[key][column[getLanguage()]];
