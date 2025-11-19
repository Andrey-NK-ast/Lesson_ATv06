// Глобальные переменные
let currentData = [];
let currentColumns = [];
let currentDataTypes = {};
let currentStartRow = 0;
let totalRows = 0;
let charts = [];

// Обработка загрузки файла
document.getElementById('uploadForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const fileInput = document.getElementById('fileInput');
    const file = fileInput.files[0];
    
    if (!file) {
        showStatus('Пожалуйста, выберите файл', 'error');
        return;
    }
    
    const formData = new FormData();
    formData.append('file', file);
    
    // Показываем загрузку
    document.getElementById('loading').classList.remove('hidden');
    document.getElementById('content').classList.add('hidden');
    document.getElementById('uploadStatus').classList.add('hidden');
    
    try {
        const response = await fetch('/upload', {
            method: 'POST',
            body: formData
        });
        
        const result = await response.json();
        
        if (result.success) {
            // Сохраняем данные
            currentData = result.data;
            currentColumns = result.columns;
            currentDataTypes = result.data_types || {};
            totalRows = result.total_rows;
            currentStartRow = 100;
            
            // Отображаем данные
            displayTable(result.data, result.columns);
            displayAnalytics(result.analytics);
            populateColumnSelects(result.columns, result.data_types);
            // Показываем автоматические диаграммы
            if (result.charts && result.charts.length > 0) {
                displayCharts(result.charts);
            }
            
            // Показываем контент
            document.getElementById('loading').classList.add('hidden');
            document.getElementById('content').classList.remove('hidden');
            showStatus('Файл успешно загружен и обработан', 'success');
            
            // Показываем кнопку "Показать ещё" если есть больше строк
            if (totalRows > 100) {
                document.getElementById('loadMoreBtn').classList.remove('hidden');
            }
            
            updateRowCounter(100, totalRows);
            
            // Показываем кнопку анализа после загрузки данных
            document.getElementById('analyzeWithAIBtn').classList.remove('hidden');
        } else {
            throw new Error(result.error || 'Ошибка загрузки файла');
        }
    } catch (error) {
        document.getElementById('loading').classList.add('hidden');
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
});

// Отображение таблицы
function displayTable(data, columns) {
    const tableHead = document.getElementById('tableHead');
    const tableBody = document.getElementById('tableBody');
    const tableWrapper = document.getElementById('tableWrapper');
    
    // Очищаем таблицу
    tableHead.innerHTML = '';
    tableBody.innerHTML = '';
    
    // Создаем заголовки
    const headerRow = document.createElement('tr');
    columns.forEach(col => {
        const th = document.createElement('th');
        th.textContent = col;
        headerRow.appendChild(th);
    });
    tableHead.appendChild(headerRow);
    
    // Заполняем данные
    data.forEach(row => {
        const tr = document.createElement('tr');
        columns.forEach(col => {
            const td = document.createElement('td');
            const value = row[col];
            td.textContent = value !== null && value !== undefined ? value : '';
            td.title = value !== null && value !== undefined ? String(value) : ''; // Подсказка при наведении
            tr.appendChild(td);
        });
        tableBody.appendChild(tr);
    });
    
    // Проверяем наличие горизонтального скролла
    setTimeout(() => {
        checkTableScroll();
    }, 100);
}

// Проверка наличия скролла в таблице
function checkTableScroll() {
    const tableWrapper = document.getElementById('tableWrapper');
    if (tableWrapper) {
        const hasScroll = tableWrapper.scrollWidth > tableWrapper.clientWidth;
        if (hasScroll) {
            tableWrapper.classList.add('has-scroll');
        } else {
            tableWrapper.classList.remove('has-scroll');
        }
    }
}

// Добавление строк в таблицу
function appendTableRows(data) {
    const tableBody = document.getElementById('tableBody');
    const columns = currentColumns;
    
    data.forEach(row => {
        const tr = document.createElement('tr');
        columns.forEach(col => {
            const td = document.createElement('td');
            const value = row[col];
            td.textContent = value !== null && value !== undefined ? value : '';
            td.title = value !== null && value !== undefined ? String(value) : ''; // Подсказка при наведении
            tr.appendChild(td);
        });
        tableBody.appendChild(tr);
    });
    
    // Проверяем наличие скролла после добавления строк
    setTimeout(() => {
        checkTableScroll();
    }, 100);
}

// Отображение аналитики
function displayAnalytics(analytics) {
    const container = document.getElementById('analytics');
    container.innerHTML = '';
    
    // Общая информация
    const infoCard = createAnalyticsCard('Всего строк', analytics.row_count);
    container.appendChild(infoCard);
    
    const colCard = createAnalyticsCard('Всего столбцов', analytics.column_count);
    container.appendChild(colCard);
    
    // Суммы по числовым столбцам
    for (const [col, sum] of Object.entries(analytics.numeric_sums)) {
        const card = createAnalyticsCard(`Сумма: ${col}`, formatNumber(sum));
        container.appendChild(card);
    }
    
    // Уникальные значения
    for (const [col, count] of Object.entries(analytics.unique_counts)) {
        const card = createAnalyticsCard(`Уникальных в ${col}`, count);
        container.appendChild(card);
    }
}

function createAnalyticsCard(title, value) {
    const card = document.createElement('div');
    card.className = 'analytics-card';
    card.innerHTML = `
        <h3>${title}</h3>
        <div class="value">${value}</div>
    `;
    return card;
}

function formatNumber(num) {
    if (num >= 1000000) {
        return (num / 1000000).toFixed(2) + 'M';
    } else if (num >= 1000) {
        return (num / 1000).toFixed(2) + 'K';
    }
    return num.toLocaleString('ru-RU', { maximumFractionDigits: 2 });
}

// Отображение диаграмм
function displayCharts(chartsData, append = false) {
    const container = document.getElementById('chartsContainer');
    
    if (!append) {
        container.innerHTML = '';
        // Уничтожаем старые диаграммы
        charts.forEach(chart => chart.destroy());
        charts = [];
    }
    
    if (chartsData.length === 0) {
        container.innerHTML = '<p style="text-align: center; color: #666;">Не удалось автоматически определить подходящие данные для диаграмм</p>';
        return;
    }
    
    chartsData.forEach((chartConfig, index) => {
        const chartWrapper = document.createElement('div');
        chartWrapper.className = 'chart-wrapper';
        
        const chartTitle = document.createElement('div');
        chartTitle.className = 'chart-title';
        chartTitle.textContent = chartConfig.title;
        chartWrapper.appendChild(chartTitle);
        
        const canvasContainer = document.createElement('div');
        canvasContainer.className = 'chart-container';
        const canvas = document.createElement('canvas');
        canvas.id = `chart-${index}`;
        canvasContainer.appendChild(canvas);
        chartWrapper.appendChild(canvasContainer);
        
        container.appendChild(chartWrapper);
        
        // Создаем диаграмму
        const ctx = canvas.getContext('2d');
        
        // Генерируем цвета для pie chart
        let backgroundColor, borderColor;
        if (chartConfig.type === 'pie') {
            const colors = [
                'rgba(0, 102, 204, 0.8)', 'rgba(0, 153, 255, 0.8)', 'rgba(51, 153, 255, 0.8)',
                'rgba(102, 178, 255, 0.8)', 'rgba(153, 204, 255, 0.8)', 'rgba(0, 76, 153, 0.8)',
                'rgba(0, 51, 102, 0.8)', 'rgba(25, 102, 178, 0.8)', 'rgba(51, 128, 204, 0.8)',
                'rgba(76, 153, 229, 0.8)'
            ];
            backgroundColor = chartConfig.labels.map((_, i) => colors[i % colors.length]);
            borderColor = 'rgba(255, 255, 255, 1)';
        } else if (chartConfig.type === 'bar') {
            backgroundColor = 'rgba(0, 102, 204, 0.6)';
            borderColor = 'rgba(0, 102, 204, 1)';
        } else {
            backgroundColor = 'rgba(0, 102, 204, 0.2)';
            borderColor = 'rgba(0, 102, 204, 1)';
        }
        
        // Проверяем и очищаем данные
        const cleanData = chartConfig.data.map(val => {
            const num = parseFloat(val);
            return isNaN(num) ? 0 : num;
        });
        
        const cleanLabels = chartConfig.labels.map(label => String(label || ''));
        
        // Проверяем, что есть данные для отображения
        if (cleanData.length === 0 || cleanLabels.length === 0) {
            console.warn('Нет данных для диаграммы:', chartConfig.title);
            return;
        }
        
        const chart = new Chart(ctx, {
            type: chartConfig.type,
            data: {
                labels: cleanLabels,
                datasets: [{
                    label: chartConfig.y_label || 'Значение',
                    data: cleanData,
                    backgroundColor: backgroundColor,
                    borderColor: borderColor,
                    borderWidth: chartConfig.type === 'pie' ? 1 : 2,
                    fill: chartConfig.type === 'line'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: chartConfig.type !== 'pie',
                        position: 'top'
                    }
                },
                scales: chartConfig.type === 'bar' ? {
                    y: {
                        beginAtZero: true
                    }
                } : chartConfig.type === 'line' ? {
                    y: {
                        beginAtZero: false
                    }
                } : undefined
            }
        });
        
        charts.push(chart);
    });
}

// Заполнение выпадающих списков столбцов
function populateColumnSelects(columns, dataTypes) {
    const xAxisSelect = document.getElementById('xAxisSelect');
    const yAxisSelect = document.getElementById('yAxisSelect');
    
    // Очищаем списки
    xAxisSelect.innerHTML = '<option value="">Выберите столбец</option>';
    yAxisSelect.innerHTML = '<option value="">Выберите столбец</option>';
    
    // Заполняем списки
    columns.forEach(col => {
        const type = dataTypes[col] || 'string';
        const typeLabel = type === 'number' ? ' (число)' : type === 'date' ? ' (дата)' : ' (текст)';
        
        // Для оси X - категориальные и даты
        if (type === 'string' || type === 'date') {
            const option = document.createElement('option');
            option.value = col;
            option.textContent = col + typeLabel;
            xAxisSelect.appendChild(option);
        }
        
        // Для оси Y - числовые
        if (type === 'number') {
            const option = document.createElement('option');
            option.value = col;
            option.textContent = col + typeLabel;
            yAxisSelect.appendChild(option);
        }
    });
}

// Создание диаграммы с выбранными параметрами
async function createCustomChart() {
    const chartType = document.getElementById('chartTypeSelect').value;
    const xAxis = document.getElementById('xAxisSelect').value;
    const yAxis = document.getElementById('yAxisSelect').value;
    
    if (!chartType) {
        showStatus('Выберите тип диаграммы', 'error');
        return;
    }
    
    if (chartType === 'pie') {
        // Для pie chart нужна только ось X (категории) и ось Y (значения)
        if (!xAxis || !yAxis) {
            showStatus('Для круговой диаграммы выберите столбец категорий (X) и столбец значений (Y)', 'error');
            return;
        }
    } else {
        // Для bar и line нужны обе оси
        if (!xAxis || !yAxis) {
            showStatus('Выберите столбцы для обеих осей', 'error');
            return;
        }
    }
    
    try {
        const response = await fetch('/create_chart', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                chart_type: chartType,
                x_axis: xAxis,
                y_axis: yAxis
            })
        });
        
        const result = await response.json();
        
        if (result.success && result.chart) {
            // Добавляем новую диаграмму к существующим
            const existingCharts = charts.length > 0 ? [] : [];
            displayCharts([result.chart], true); // true = добавить к существующим
            showStatus('Диаграмма успешно создана', 'success');
        } else {
            throw new Error(result.error || 'Ошибка создания диаграммы');
        }
    } catch (error) {
        showStatus(`Ошибка: ${error.message}`, 'error');
    }
}

// Обработчики кнопок
document.getElementById('createChartBtn').addEventListener('click', createCustomChart);

document.getElementById('clearChartsBtn').addEventListener('click', () => {
    charts.forEach(chart => chart.destroy());
    charts = [];
    document.getElementById('chartsContainer').innerHTML = '';
    showStatus('Все диаграммы очищены', 'success');
});

// Загрузка дополнительных строк
document.getElementById('loadMoreBtn').addEventListener('click', async () => {
    const btn = document.getElementById('loadMoreBtn');
    btn.disabled = true;
    btn.textContent = 'Загрузка...';
    
    try {
        const response = await fetch('/get_more_rows', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ start_row: currentStartRow })
        });
        
        const result = await response.json();
        
        if (result.success) {
            appendTableRows(result.data);
            currentStartRow += 100;
            updateRowCounter(Math.min(currentStartRow, totalRows), totalRows);
            
            if (!result.has_more) {
                btn.classList.add('hidden');
            }
        } else {
            throw new Error(result.error || 'Ошибка загрузки данных');
        }
    } catch (error) {
        showStatus(`Ошибка: ${error.message}`, 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = 'Показать ещё 100 строк';
    }
});

// Обновление счетчика строк
function updateRowCounter(current, total) {
    const counter = document.getElementById('rowCounter');
    counter.textContent = `Показано: ${current} из ${total} строк`;
}

// Показ статусного сообщения
function showStatus(message, type) {
    const statusEl = document.getElementById('uploadStatus');
    statusEl.textContent = message;
    statusEl.className = `status-message ${type}`;
    statusEl.classList.remove('hidden');
    
    if (type === 'success') {
        setTimeout(() => {
            statusEl.classList.add('hidden');
        }, 3000);
    }
}

// Форматирование markdown текста
function formatMarkdown(text) {
    if (!text) return '';
    
    // Экранируем HTML для безопасности
    let html = text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
    
    // Обрабатываем жирный текст **текст**
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    
    // Обрабатываем курсив *текст* (только если не часть жирного)
    html = html.replace(/(?<!\*)\*([^*]+?)\*(?!\*)/g, '<em>$1</em>');
    
    // Обрабатываем переносы строк
    html = html.replace(/\n/g, '<br>');
    
    // Обрабатываем нумерованные списки (1. 2. и т.д.)
    html = html.replace(/^(\d+\.\s+.+)$/gm, '<li>$1</li>');
    if (html.includes('<li>')) {
        html = '<ol>' + html.replace(/<\/li>\s*<li>/g, '</li><li>') + '</ol>';
    }
    
    // Обрабатываем маркированные списки (- или •)
    html = html.replace(/^[-•]\s+(.+)$/gm, '<li>$1</li>');
    if (html.includes('<li>') && !html.includes('<ol>')) {
        html = '<ul>' + html.replace(/<\/li>\s*<li>/g, '</li><li>') + '</ul>';
    }
    
    return html;
}

// Анализ данных через YandexGPT
async function analyzeWithAI() {
    const btn = document.getElementById('analyzeWithAIBtn');
    const placeholder = document.getElementById('aiPlaceholder');
    const resultDiv = document.getElementById('aiAnalysisResult');
    const loadingDiv = document.getElementById('aiLoading');
    const analysisText = document.getElementById('aiAnalysisText');
    
    // Показываем загрузку
    btn.classList.add('hidden');
    placeholder.classList.add('hidden');
    loadingDiv.classList.remove('hidden');
    resultDiv.classList.add('hidden');
    
    try {
        // Берем первые 15 строк данных
        const dataToAnalyze = currentData.slice(0, 15);
        
        const response = await fetch('/analyze_with_ai', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                table_data: dataToAnalyze,
                columns: currentColumns
            })
        });
        
        const result = await response.json();
        
        if (result.success) {
            // Показываем результат с обработкой markdown
            analysisText.innerHTML = formatMarkdown(result.analysis);
            loadingDiv.classList.add('hidden');
            resultDiv.classList.remove('hidden');
        } else {
            throw new Error(result.error || 'Ошибка анализа');
        }
    } catch (error) {
        loadingDiv.classList.add('hidden');
        placeholder.classList.remove('hidden');
        btn.classList.remove('hidden');
        showStatus(`Ошибка анализа: ${error.message}`, 'error');
    }
}

// Обработчики кнопок анализа
document.getElementById('analyzeWithAIBtn').addEventListener('click', analyzeWithAI);

document.getElementById('analyzeAgainBtn').addEventListener('click', () => {
    document.getElementById('aiAnalysisResult').classList.add('hidden');
    document.getElementById('aiPlaceholder').classList.remove('hidden');
    document.getElementById('analyzeWithAIBtn').classList.remove('hidden');
});

