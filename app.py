#!/usr/bin/env python3
"""
Веб-приложение для анализа Excel, CSV и PDF файлов.
Позволяет загружать, просматривать и анализировать данные из Excel, CSV и PDF.
"""

from flask import Flask, render_template, request, jsonify
import pandas as pd
import os
import csv
from datetime import datetime
from typing import Dict, Any, List, Optional
import numpy as np
import pdfplumber
import sys
import importlib.util

# Динамический импорт модуля с дефисом в имени
spec = importlib.util.spec_from_file_location("generate_deferred", "generate-deferred.py")
generate_deferred = importlib.util.module_from_spec(spec)
sys.modules["generate_deferred"] = generate_deferred
spec.loader.exec_module(generate_deferred)

from generate_deferred import YandexGPTProcessor, YandexGPTError, YandexGPTConfigError

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.config['SECRET_KEY'] = 'your-secret-key-here'

# Создаем папку для загрузок
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Инициализация YandexGPT процессора (ленивая инициализация)
_yandex_processor = None

def get_yandex_processor() -> Optional[YandexGPTProcessor]:
    """Получить экземпляр YandexGPT процессора (ленивая инициализация)."""
    global _yandex_processor
    if _yandex_processor is None:
        try:
            _yandex_processor = YandexGPTProcessor()
        except YandexGPTConfigError as e:
            # Если нет настроек, возвращаем None - функционал будет недоступен
            return None
        except Exception as e:
            return None
    return _yandex_processor


def detect_csv_delimiter(filepath: str, sample_size: int = 1024) -> str:
    """
    Автоматически определяет разделитель в CSV файле.
    
    Args:
        filepath: Путь к CSV файлу
        sample_size: Размер выборки для анализа (в байтах)
    
    Returns:
        Найденный разделитель (по умолчанию ',')
    """
    delimiters = [',', ';', '\t', '|']
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        sample = f.read(sample_size)
    
    # Подсчитываем количество каждого разделителя
    delimiter_counts = {}
    for delim in delimiters:
        delimiter_counts[delim] = sample.count(delim)
    
    # Возвращаем разделитель с максимальным количеством
    detected = max(delimiter_counts, key=delimiter_counts.get)
    
    # Если разделитель не найден или найден редко, используем запятую
    if delimiter_counts[detected] < 5:
        return ','
    
    return detected


def extract_table_from_pdf(filepath: str, page_number: int = 0) -> pd.DataFrame:
    """
    Извлекает первую таблицу из PDF файла.
    
    Args:
        filepath: Путь к PDF файлу
        page_number: Номер страницы (начиная с 0, по умолчанию 0 - первая страница)
    
    Returns:
        DataFrame с извлеченными данными
    
    Raises:
        ValueError: Если таблица не найдена или файл не читается
    """
    try:
        with pdfplumber.open(filepath) as pdf:
            # Проверяем количество страниц
            if len(pdf.pages) == 0:
                raise ValueError('PDF файл не содержит страниц')
            
            # Проверяем номер страницы
            if page_number >= len(pdf.pages):
                page_number = 0  # Используем первую страницу, если указанная не существует
            
            # Пробуем извлечь таблицы со всех страниц, начиная с указанной
            best_table = None
            best_table_size = 0
            
            # Пробуем несколько страниц (до 5 страниц)
            for page_idx in range(page_number, min(page_number + 5, len(pdf.pages))):
                page = pdf.pages[page_idx]
                
                # Пробуем разные настройки для извлечения таблиц
                table_settings = [
                    {},  # Настройки по умолчанию
                    {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
                    {"vertical_strategy": "text", "horizontal_strategy": "text"},
                    {"vertical_strategy": "explicit", "horizontal_strategy": "explicit"},
                    {"vertical_strategy": "lines_strict", "horizontal_strategy": "lines_strict"},
                    {"vertical_strategy": "text", "horizontal_strategy": "lines"},
                    {"vertical_strategy": "lines", "horizontal_strategy": "text"},
                    {"snap_tolerance": 5, "join_tolerance": 3},
                    {"edge_min_length": 3, "min_words_vertical": 1, "min_words_horizontal": 1},
                ]
                
                for settings in table_settings:
                    try:
                        tables = page.extract_tables(table_settings=settings)
                        
                        if tables and len(tables) > 0:
                            # Ищем самую большую таблицу
                            for table in tables:
                                if table and len(table) > 0:
                                    # Подсчитываем размер таблицы (количество непустых ячеек)
                                    table_size = sum(1 for row in table if row for cell in row if cell and str(cell).strip())
                                    
                                    if table_size > best_table_size:
                                        best_table = table
                                        best_table_size = table_size
                                        page_number = page_idx
                    except:
                        continue
            
            if best_table is None or len(best_table) == 0:
                # Если не нашли таблицу стандартным способом, пробуем извлечь через текст
                page = pdf.pages[page_number]
                text = page.extract_text()
                if not text or len(text.strip()) < 10:
                    raise ValueError(f'На странице {page_number + 1} не найдено таблиц или текста')
                else:
                    raise ValueError(f'На странице {page_number + 1} не найдено таблиц. Попробуйте другой PDF файл.')
            
            # Берем лучшую найденную таблицу
            first_table = best_table
            
            if not first_table or len(first_table) == 0:
                raise ValueError('Таблица пуста')
            
            # Преобразуем в DataFrame
            # Определяем, есть ли заголовки (первая строка обычно заголовки)
            if len(first_table) < 1:
                raise ValueError('Таблица пуста')
            
            # Пробуем определить заголовки
            # Если первая строка содержит много текста и мало чисел - это заголовки
            first_row = first_table[0]
            has_headers = False
            
            if len(first_table) > 1:
                # Проверяем, похожа ли первая строка на заголовки
                first_row_text_ratio = sum(1 for cell in first_row if cell and not str(cell).strip().replace('.', '').replace('-', '').isdigit())
                if first_row_text_ratio > len(first_row) * 0.5:
                    has_headers = True
            
            if has_headers and len(first_table) >= 2:
                headers = first_table[0]
                data_rows = first_table[1:]
            else:
                # Если нет явных заголовков, создаем их
                max_cols = max(len(row) for row in first_table if row)
                headers = [f'Столбец_{i+1}' for i in range(max_cols)]
                data_rows = first_table
            
            # Очищаем заголовки от None и пустых значений
            clean_headers = []
            for i, header in enumerate(headers):
                if header is None or str(header).strip() == '':
                    clean_headers.append(f'Столбец_{i+1}')
                else:
                    clean_headers.append(str(header).strip())
            
            # Нормализуем количество столбцов во всех строках
            max_cols = len(clean_headers)
            normalized_rows = []
            for row in data_rows:
                if row:
                    normalized_row = list(row) + [None] * (max_cols - len(row))
                    normalized_row = normalized_row[:max_cols]
                    normalized_rows.append(normalized_row)
                else:
                    normalized_rows.append([None] * max_cols)
            
            # Создаем DataFrame
            df = pd.DataFrame(normalized_rows, columns=clean_headers)
            
            # Удаляем полностью пустые строки
            df = df.dropna(how='all')
            
            # Удаляем полностью пустые столбцы
            df = df.dropna(axis=1, how='all')
            
            if df.empty:
                raise ValueError('После очистки таблица оказалась пустой')
            
            # Очищаем данные от лишних пробелов и символов
            for col in df.columns:
                # Сохраняем оригинальные значения перед обработкой
                original_values = df[col].copy()
                
                # Очищаем строковые значения
                df[col] = df[col].apply(lambda x: str(x).strip() if x is not None and pd.notna(x) else None)
                df[col] = df[col].replace(['', 'None', 'nan', 'NaN', 'None', 'NULL', 'null'], None)
                
                # Пытаемся автоматически конвертировать типы данных
                # Но только если столбец не полностью пустой
                non_null_count = df[col].notna().sum()
                if non_null_count > 0:
                    # Пробуем конвертировать в числа только если большинство значений числовые
                    try:
                        # Создаем временную серию для проверки
                        temp_series = df[col].dropna().astype(str)
                        # Заменяем запятые на точки для десятичных чисел
                        temp_series = temp_series.str.replace(',', '.', regex=False)
                        # Удаляем пробелы
                        temp_series = temp_series.str.replace(' ', '', regex=False)
                        
                        # Пробуем конвертировать
                        numeric_values = pd.to_numeric(temp_series, errors='coerce')
                        # Если больше 50% значений успешно конвертировались - конвертируем весь столбец
                        if numeric_values.notna().sum() / len(temp_series) > 0.5:
                            df[col] = df[col].astype(str).str.replace(',', '.', regex=False)
                            df[col] = df[col].str.replace(' ', '', regex=False)
                            df[col] = pd.to_numeric(df[col], errors='coerce')
                    except:
                        # Если не получилось, оставляем как строку
                        pass
            
            return df
            
    except Exception as e:
        # Обрабатываем различные типы ошибок pdfplumber
        error_msg = str(e)
        if 'PDF' in error_msg or 'pdf' in error_msg or 'syntax' in error_msg.lower():
            raise ValueError(f'Ошибка чтения PDF файла: {error_msg}')
        if isinstance(e, ValueError):
            raise
        raise ValueError(f'Ошибка обработки PDF: {error_msg}')


def detect_data_types(df: pd.DataFrame) -> Dict[str, str]:
    """
    Определяет типы данных для каждого столбца.
    
    Returns:
        Словарь {column_name: data_type}
    """
    types = {}
    for col in df.columns:
        col_data = df[col].dropna()
        
        if col_data.empty:
            types[col] = 'string'
            continue
        
        # Проверяем на дату
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            types[col] = 'date'
        elif pd.api.types.is_numeric_dtype(df[col]):
            # Дополнительная проверка: если все значения целые и в разумном диапазоне дат
            if col_data.dtype in [np.int64, np.int32, np.float64, np.float32]:
                # Проверяем, не является ли это годом (например, 2000-2100)
                if col_data.min() >= 1900 and col_data.max() <= 2100 and col_data.dtype in [np.int64, np.int32]:
                    # Может быть годом, но оставляем как число для гибкости
                    types[col] = 'number'
                else:
                    types[col] = 'number'
            else:
                types[col] = 'number'
        else:
            # Пробуем распознать дату в строках
            try:
                # Берем больше образцов для проверки
                sample = col_data.head(20) if len(col_data) > 20 else col_data
                pd.to_datetime(sample, errors='raise')
                types[col] = 'date'
            except:
                # Пробуем определить, не является ли столбец числовым, но в строковом формате
                try:
                    # Пробуем конвертировать в числа
                    numeric_sample = pd.to_numeric(col_data.head(10), errors='coerce')
                    if numeric_sample.notna().sum() / len(numeric_sample) > 0.7:
                        types[col] = 'number'
                    else:
                        types[col] = 'string'
                except:
                    types[col] = 'string'
    
    return types


def calculate_analytics(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Вычисляет базовую аналитику по данным.
    
    Returns:
        Словарь с аналитикой
    """
    analytics = {
        'numeric_sums': {},
        'unique_counts': {},
        'row_count': len(df),
        'column_count': len(df.columns)
    }
    
    # Суммы по числовым столбцам
    numeric_cols = df.select_dtypes(include=[np.number]).columns
    for col in numeric_cols:
        analytics['numeric_sums'][col] = float(df[col].sum())
    
    # Количество уникальных значений
    for col in df.columns:
        analytics['unique_counts'][col] = int(df[col].nunique())
    
    return analytics


def find_chart_patterns(df: pd.DataFrame, data_types: Dict[str, str], chart_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Находит паттерны для построения диаграмм.
    
    Args:
        df: DataFrame с данными
        data_types: Словарь типов данных
        chart_type: Тип диаграммы ('bar', 'line', 'pie', None - все доступные)
    
    Returns:
        Список конфигураций для диаграмм
    """
    charts = []
    
    categorical_cols = [col for col, dtype in data_types.items() if dtype == 'string']
    numeric_cols = [col for col, dtype in data_types.items() if dtype == 'number']
    date_cols = [col for col, dtype in data_types.items() if dtype == 'date']
    
    # Bar chart: категориальный столбец + числовой
    if (chart_type is None or chart_type == 'bar') and categorical_cols and numeric_cols:
        for cat_col in categorical_cols[:2]:  # Берем до 2 категориальных столбцов
            for num_col in numeric_cols[:2]:  # И до 2 числовых
                try:
                    # Убеждаемся, что числовой столбец действительно числовой
                    df_copy = df.copy()
                    df_copy[num_col] = pd.to_numeric(df_copy[num_col], errors='coerce')
                    df_copy = df_copy.dropna(subset=[cat_col, num_col])
                    
                    if len(df_copy) == 0:
                        continue
                    
                    grouped = df_copy.groupby(cat_col)[num_col].sum().head(15)
                    if len(grouped) > 1:  # Только если есть несколько категорий
                        # Фильтруем NaN значения
                        grouped = grouped.dropna()
                        if len(grouped) > 0:
                            # Очищаем данные от NaN перед добавлением
                            clean_data = []
                            clean_labels = []
                            for k, v in grouped.items():
                                if pd.notna(v) and pd.notna(k):
                                    clean_data.append(float(v))
                                    clean_labels.append(str(k))
                            
                            if len(clean_data) > 0:
                                charts.append({
                                    'type': 'bar',
                                    'title': f'{num_col} по {cat_col}',
                                    'labels': clean_labels,
                                    'data': clean_data,
                                    'x_label': cat_col,
                                    'y_label': num_col
                                })
                except Exception as e:
                    # Логируем ошибку для отладки (можно убрать в продакшене)
                    pass
    
    # Line chart: дата + числовое значение
    if (chart_type is None or chart_type == 'line') and date_cols and numeric_cols:
        for date_col in date_cols[:1]:  # Берем первую дату
            for num_col in numeric_cols[:2]:  # И до 2 числовых столбцов
                try:
                    df_copy = df.copy()
                    df_copy[date_col] = pd.to_datetime(df_copy[date_col], errors='coerce')
                    df_copy = df_copy.dropna(subset=[date_col, num_col])
                    df_copy = df_copy.sort_values(date_col)
                    
                    if len(df_copy) > 1:
                        # Убеждаемся, что числовой столбец действительно числовой
                        df_copy[num_col] = pd.to_numeric(df_copy[num_col], errors='coerce')
                        df_copy = df_copy.dropna(subset=[date_col, num_col])
                        
                        if len(df_copy) > 1:
                            # Берем последние 100 точек для читаемости
                            df_copy = df_copy.tail(100)
                            
                            # Очищаем данные от NaN
                            clean_labels = []
                            clean_data = []
                            for idx, row in df_copy.iterrows():
                                date_val = row[date_col]
                                num_val = row[num_col]
                                if pd.notna(date_val) and pd.notna(num_val):
                                    clean_labels.append(date_val.strftime('%Y-%m-%d'))
                                    clean_data.append(float(num_val))
                            
                            if len(clean_data) > 1:
                                charts.append({
                                    'type': 'line',
                                    'title': f'{num_col} по времени ({date_col})',
                                    'labels': clean_labels,
                                    'data': clean_data,
                                    'x_label': date_col,
                                    'y_label': num_col
                                })
                except:
                    pass
    
    # Pie chart: категориальный столбец с числовыми значениями
    if (chart_type is None or chart_type == 'pie') and categorical_cols and numeric_cols:
        for cat_col in categorical_cols[:1]:
            for num_col in numeric_cols[:1]:
                try:
                    # Убеждаемся, что числовой столбец действительно числовой
                    df_copy = df.copy()
                    df_copy[num_col] = pd.to_numeric(df_copy[num_col], errors='coerce')
                    df_copy = df_copy.dropna(subset=[cat_col, num_col])
                    
                    if len(df_copy) == 0:
                        continue
                    
                    grouped = df_copy.groupby(cat_col)[num_col].sum().head(10)
                    grouped = grouped.dropna()
                    
                    if len(grouped) > 1 and len(grouped) <= 10:
                        # Очищаем данные от NaN перед добавлением
                        clean_data = []
                        clean_labels = []
                        for k, v in grouped.items():
                            if pd.notna(v) and pd.notna(k):
                                clean_data.append(float(v))
                                clean_labels.append(str(k))
                        
                        if len(clean_data) > 1:
                            charts.append({
                                'type': 'pie',
                                'title': f'Распределение {num_col} по {cat_col}',
                                'labels': clean_labels,
                                'data': clean_data,
                                'x_label': cat_col,
                                'y_label': num_col
                            })
                except:
                    pass
    
    return charts


@app.route('/')
def index():
    """Главная страница."""
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_file():
    """Обработка загрузки файла."""
    if 'file' not in request.files:
        return jsonify({'error': 'Файл не найден'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'Файл не выбран'}), 400
    
    # Проверяем расширение файла
    if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls') or 
            file.filename.endswith('.csv') or file.filename.endswith('.pdf')):
        return jsonify({'error': 'Поддерживаются только файлы .xlsx, .xls, .csv и .pdf'}), 400
    
    try:
        # Сохраняем файл
        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Читаем файл в зависимости от типа
        if filename.endswith('.csv'):
            # Определяем разделитель для CSV
            delimiter = detect_csv_delimiter(filepath)
            # Пробуем разные кодировки
            encodings = ['utf-8', 'cp1251', 'latin-1', 'iso-8859-1']
            df = None
            for encoding in encodings:
                try:
                    df = pd.read_csv(filepath, delimiter=delimiter, encoding=encoding, low_memory=False)
                    break
                except:
                    continue
            if df is None:
                raise ValueError('Не удалось прочитать CSV файл. Проверьте кодировку.')
        elif filename.endswith('.pdf'):
            # Извлекаем таблицу из PDF
            try:
                df = extract_table_from_pdf(filepath, page_number=0)
            except ValueError as e:
                raise ValueError(f'Ошибка извлечения таблицы из PDF: {str(e)}')
        else:
            # Читаем Excel
            df = pd.read_excel(filepath, engine='openpyxl' if filename.endswith('.xlsx') else None)
        
        # Очищаем старые файлы (оставляем только последний)
        for old_file in os.listdir(app.config['UPLOAD_FOLDER']):
            if old_file != filename:
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], old_file))
                except:
                    pass
        
        # Определяем типы данных
        data_types = detect_data_types(df)
        
        # Вычисляем аналитику
        analytics = calculate_analytics(df)
        
        # Находим паттерны для диаграмм (все типы)
        charts = find_chart_patterns(df, data_types)
        
        # Подготавливаем данные для отправки
        # Конвертируем первые 100 строк в JSON
        df_head = df.head(100)
        
        # Заменяем NaN, NaT и другие невалидные значения на None для JSON
        df_head = df_head.replace([np.nan, pd.NA, pd.NaT], None)
        df_head = df_head.where(pd.notnull(df_head), None)
        
        # Конвертируем в словарь и дополнительно очищаем от NaN
        data_dict = df_head.to_dict(orient='records')
        # Дополнительная очистка на случай, если что-то пропустили
        for record in data_dict:
            for key, value in record.items():
                if pd.isna(value) if hasattr(pd, 'isna') else (value != value):  # Проверка на NaN
                    record[key] = None
                elif isinstance(value, (float, int)) and (value != value):  # Проверка на NaN для чисел
                    record[key] = None
        
        result = {
            'success': True,
            'data': data_dict,
            'columns': list(df.columns),
            'total_rows': len(df),
            'data_types': data_types,
            'analytics': analytics,
            'charts': charts,
            'file_type': 'csv' if filename.endswith('.csv') else ('pdf' if filename.endswith('.pdf') else 'excel')
        }
        
        return jsonify(result)
        
    except ValueError as e:
        # Ошибки валидации (например, таблица не найдена в PDF)
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        # Прочие ошибки
        return jsonify({'error': f'Ошибка обработки файла: {str(e)}'}), 500


@app.route('/get_more_rows', methods=['POST'])
def get_more_rows():
    """Получить следующие 100 строк."""
    data = request.get_json()
    start_row = data.get('start_row', 0)
    
    # Находим последний загруженный файл
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    if not files:
        return jsonify({'error': 'Файл не найден'}), 400
    
    latest_file = max(files, key=lambda f: os.path.getctime(
        os.path.join(app.config['UPLOAD_FOLDER'], f)
    ))
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], latest_file)
    
    try:
        # Читаем файл в зависимости от типа
        if latest_file.endswith('.csv'):
            delimiter = detect_csv_delimiter(filepath)
            encodings = ['utf-8', 'cp1251', 'latin-1', 'iso-8859-1']
            df = None
            for encoding in encodings:
                try:
                    df = pd.read_csv(filepath, delimiter=delimiter, encoding=encoding, low_memory=False)
                    break
                except:
                    continue
            if df is None:
                raise ValueError('Не удалось прочитать CSV файл')
        elif latest_file.endswith('.pdf'):
            # Извлекаем таблицу из PDF
            df = extract_table_from_pdf(filepath, page_number=0)
        else:
            df = pd.read_excel(filepath, engine='openpyxl' if latest_file.endswith('.xlsx') else None)
        
        # Берем следующие 100 строк
        df_slice = df.iloc[start_row:start_row + 100]
        # Заменяем NaN, NaT и другие невалидные значения на None для JSON
        df_slice = df_slice.replace([np.nan, pd.NA, pd.NaT], None)
        df_slice = df_slice.where(pd.notnull(df_slice), None)
        
        # Конвертируем в словарь и дополнительно очищаем от NaN
        data_dict = df_slice.to_dict(orient='records')
        # Дополнительная очистка на случай, если что-то пропустили
        for record in data_dict:
            for key, value in record.items():
                if pd.isna(value) if hasattr(pd, 'isna') else (value != value):  # Проверка на NaN
                    record[key] = None
                elif isinstance(value, (float, int)) and (value != value):  # Проверка на NaN для чисел
                    record[key] = None
        
        return jsonify({
            'success': True,
            'data': data_dict,
            'has_more': start_row + 100 < len(df)
        })
        
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': f'Ошибка загрузки данных: {str(e)}'}), 500


def get_dataframe_from_file(filepath: str, filename: str) -> pd.DataFrame:
    """Вспомогательная функция для чтения файла в DataFrame."""
    if filename.endswith('.csv'):
        delimiter = detect_csv_delimiter(filepath)
        encodings = ['utf-8', 'cp1251', 'latin-1', 'iso-8859-1']
        df = None
        for encoding in encodings:
            try:
                df = pd.read_csv(filepath, delimiter=delimiter, encoding=encoding, low_memory=False)
                break
            except:
                continue
        if df is None:
            raise ValueError('Не удалось прочитать CSV файл')
    elif filename.endswith('.pdf'):
        df = extract_table_from_pdf(filepath, page_number=0)
    else:
        df = pd.read_excel(filepath, engine='openpyxl' if filename.endswith('.xlsx') else None)
    return df


@app.route('/create_chart', methods=['POST'])
def create_chart():
    """Создать диаграмму с выбранными параметрами."""
    data = request.get_json()
    chart_type = data.get('chart_type', 'bar')
    x_axis = data.get('x_axis', '')
    y_axis = data.get('y_axis', '')
    
    if not x_axis or not y_axis:
        return jsonify({'error': 'Необходимо выбрать столбцы для обеих осей'}), 400
    
    # Находим последний загруженный файл
    files = os.listdir(app.config['UPLOAD_FOLDER'])
    if not files:
        return jsonify({'error': 'Файл не найден'}), 400
    
    latest_file = max(files, key=lambda f: os.path.getctime(
        os.path.join(app.config['UPLOAD_FOLDER'], f)
    ))
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], latest_file)
    
    try:
        # Читаем файл
        df = get_dataframe_from_file(filepath, latest_file)
        
        # Проверяем наличие столбцов
        if x_axis not in df.columns:
            return jsonify({'error': f'Столбец "{x_axis}" не найден'}), 400
        if y_axis not in df.columns:
            return jsonify({'error': f'Столбец "{y_axis}" не найден'}), 400
        
        # Определяем типы данных
        data_types = detect_data_types(df)
        
        # Создаем диаграмму
        chart = create_custom_chart(df, chart_type, x_axis, y_axis, data_types)
        
        if chart:
            return jsonify({
                'success': True,
                'chart': chart
            })
        else:
            return jsonify({'error': 'Не удалось создать диаграмму с выбранными параметрами'}), 400
        
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': f'Ошибка создания диаграммы: {str(e)}'}), 500


def create_custom_chart(df: pd.DataFrame, chart_type: str, x_axis: str, y_axis: str, data_types: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Создает диаграмму с указанными параметрами."""
    try:
        # Подготавливаем данные
        df_copy = df.copy()
        
        # Для числового столбца Y конвертируем в числа
        if data_types.get(y_axis) == 'number':
            df_copy[y_axis] = pd.to_numeric(df_copy[y_axis], errors='coerce')
        else:
            # Пробуем конвертировать
            df_copy[y_axis] = pd.to_numeric(df_copy[y_axis], errors='coerce')
        
        # Удаляем строки с NaN в нужных столбцах
        df_copy = df_copy.dropna(subset=[x_axis, y_axis])
        
        if len(df_copy) == 0:
            return None
        
        if chart_type == 'bar':
            # Группируем по X и суммируем Y
            grouped = df_copy.groupby(x_axis)[y_axis].sum().head(20)
            grouped = grouped.dropna()
            
            if len(grouped) == 0:
                return None
            
            return {
                'type': 'bar',
                'title': f'{y_axis} по {x_axis}',
                'labels': [str(k) for k in grouped.keys()],
                'data': [float(v) if pd.notna(v) else 0.0 for v in grouped.values()],
                'x_label': x_axis,
                'y_label': y_axis
            }
        
        elif chart_type == 'line':
            # Для line chart нужна сортировка по X
            if data_types.get(x_axis) == 'date':
                df_copy[x_axis] = pd.to_datetime(df_copy[x_axis], errors='coerce')
                df_copy = df_copy.dropna(subset=[x_axis])
                df_copy = df_copy.sort_values(x_axis)
                labels = df_copy[x_axis].dt.strftime('%Y-%m-%d').tolist()
            else:
                # Пробуем сортировать как числа или оставляем как есть
                try:
                    df_copy[x_axis] = pd.to_numeric(df_copy[x_axis], errors='coerce')
                    df_copy = df_copy.dropna(subset=[x_axis])
                    df_copy = df_copy.sort_values(x_axis)
                    labels = [str(v) for v in df_copy[x_axis].tolist()]
                except:
                    df_copy = df_copy.sort_values(x_axis)
                    labels = [str(v) for v in df_copy[x_axis].tolist()]
            
            # Берем последние 100 точек
            df_copy = df_copy.tail(100)
            
            return {
                'type': 'line',
                'title': f'{y_axis} по {x_axis}',
                'labels': labels[-100:] if len(labels) > 100 else labels,
                'data': [float(v) if pd.notna(v) else 0.0 for v in df_copy[y_axis].tolist()],
                'x_label': x_axis,
                'y_label': y_axis
            }
        
        elif chart_type == 'pie':
            # Группируем по X и суммируем Y
            grouped = df_copy.groupby(x_axis)[y_axis].sum().head(15)
            grouped = grouped.dropna()
            
            if len(grouped) == 0 or len(grouped) > 15:
                return None
            
            return {
                'type': 'pie',
                'title': f'Распределение {y_axis} по {x_axis}',
                'labels': [str(k) for k in grouped.keys()],
                'data': [float(v) if pd.notna(v) else 0.0 for v in grouped.values()],
                'x_label': x_axis,
                'y_label': y_axis
            }
        
        return None
        
    except Exception as e:
        return None


def format_table_data_for_prompt(data: List[Dict[str, Any]], columns: List[str]) -> str:
    """
    Форматирует табличные данные для отправки в промпт.
    
    Args:
        data: Список словарей с данными строк
        columns: Список названий столбцов
    
    Returns:
        Отформатированная строка с данными таблицы
    """
    if not data or not columns:
        return "Данные отсутствуют"
    
    # Создаем текстовое представление таблицы
    lines = []
    
    # Заголовки
    header = " | ".join(str(col) for col in columns)
    lines.append(header)
    lines.append("-" * len(header))
    
    # Данные
    for row in data:
        row_values = []
        for col in columns:
            value = row.get(col, '')
            if value is None:
                value = ''
            row_values.append(str(value))
        lines.append(" | ".join(row_values))
    
    return "\n".join(lines)


@app.route('/analyze_with_ai', methods=['POST'])
def analyze_with_ai():
    """Анализ данных через YandexGPT."""
    data = request.get_json()
    
    table_data = data.get('table_data', [])
    columns = data.get('columns', [])
    
    if not table_data or not columns:
        return jsonify({'error': 'Данные таблицы не предоставлены'}), 400
    
    # Получаем процессор
    processor = get_yandex_processor()
    if processor is None:
        return jsonify({
            'error': 'YandexGPT не настроен. Проверьте переменные окружения YANDEX_FOLDER_ID и YANDEX_API_KEY в файле .env'
        }), 503
    
    try:
        # Форматируем данные таблицы
        table_text = format_table_data_for_prompt(table_data, columns)
        
        # Формируем системный промпт
        system_prompt = """Ты - аналитическая система с большим опытом. Твоя задача - анализировать табличные данные, делать выводы и находить аномалии или интересные тенденции."""
        
        # Формируем пользовательский запрос
        user_prompt = f"""Вот первые {len(table_data)} строк таблицы:

{table_text}

Проанализируй эти данные и предоставь краткий аналитический отчет:
1. Общая характеристика данных
2. Выявленные закономерности или тренды
3. Аномалии или необычные значения (если есть)
4. Рекомендации по дальнейшему анализу

Ответ должен быть структурированным и понятным."""
        
        # Отправляем запрос в YandexGPT
        response = processor.process_simple(
            user_text=user_prompt,
            system_text=system_prompt,
            temperature=0.7
        )
        
        return jsonify({
            'success': True,
            'analysis': response
        })
        
    except YandexGPTError as e:
        return jsonify({'error': f'Ошибка YandexGPT: {str(e)}'}), 500
    except Exception as e:
        return jsonify({'error': f'Ошибка анализа: {str(e)}'}), 500


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

