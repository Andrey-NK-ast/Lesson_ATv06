#!/usr/bin/env python3
"""
Модуль для работы с Yandex Cloud ML SDK.
Предоставляет удобный интерфейс для отправки отложенных запросов к YandexGPT.

Пример использования в боте:
    from generate_deferred import YandexGPTProcessor
    
    processor = YandexGPTProcessor()
    result = processor.process_text("Привет, как дела?")
    print(result)
"""

from __future__ import annotations
import os
import time
import logging
from typing import Optional, Dict, Any, List
from dotenv import load_dotenv
from yandex_cloud_ml_sdk import YCloudML

# Загружаем переменные окружения (только если файл .env существует)
load_dotenv()

# Настройка логирования (только если не настроено извне)
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
logger = logging.getLogger(__name__)


class YandexGPTError(Exception):
    """Базовое исключение для ошибок YandexGPTProcessor."""
    pass


class YandexGPTConfigError(YandexGPTError):
    """Ошибка конфигурации (неверные credentials)."""
    pass


class YandexGPTTimeoutError(YandexGPTError):
    """Ошибка таймаута."""
    pass


class YandexGPTAPIError(YandexGPTError):
    """Ошибка API Yandex Cloud."""
    pass


class YandexGPTProcessor:
    """
    Класс для обработки запросов к YandexGPT через отложенные операции.
    """
    
    def __init__(
        self,
        folder_id: Optional[str] = None,
        auth: Optional[str] = None,
        model: str = "yandexgpt"
    ):
        """
        Инициализация процессора YandexGPT.
        
        Args:
            folder_id: Идентификатор каталога Yandex Cloud.
                      Если не указан, берется из переменной окружения YANDEX_FOLDER_ID.
            auth: API-ключ для аутентификации.
                  Если не указан, берется из переменной окружения YANDEX_API_KEY.
            model: Название модели (по умолчанию "yandexgpt).
        """
        self.folder_id = folder_id or os.getenv("YANDEX_FOLDER_ID")
        self.auth = auth or os.getenv("YANDEX_API_KEY")
        
        if not self.folder_id:
            raise YandexGPTConfigError(
                "folder_id не указан и не найден в переменных окружения YANDEX_FOLDER_ID"
            )
        if not self.auth:
            raise YandexGPTConfigError(
                "auth не указан и не найден в переменных окружения YANDEX_API_KEY"
            )
        
        try:
            self.sdk = YCloudML(
                folder_id=self.folder_id,
                auth=self.auth,
            )
            self.model = self.sdk.models.completions(model)
            self.model_name = model
            logger.info(f"Инициализирован YandexGPTProcessor с моделью: {model}")
        except Exception as e:
            logger.error(f"Ошибка при инициализации SDK: {e}")
            raise YandexGPTConfigError(f"Ошибка инициализации SDK: {e}") from e
    
    def create_operation(
        self,
        messages: List[Dict[str, str]],
        **kwargs
    ) -> Any:
        """
        Создает отложенную операцию для обработки сообщений.
        
        Args:
            messages: Список сообщений в формате [{"role": "system/user", "text": "..."}]
            **kwargs: Дополнительные параметры модели (temperature, max_tokens и т.д.)
        
        Returns:
            Объект операции для дальнейшей работы.
        
        Raises:
            Exception: При ошибке создания операции.
        """
        try:
            logger.info(f"Создание операции для {len(messages)} сообщений")
            configured_model = self.model.configure(**kwargs)
            operation = configured_model.run_deferred(messages)
            logger.info("Операция успешно создана")
            return operation
        except Exception as e:
            logger.error(f"Ошибка при создании операции: {e}")
            raise YandexGPTAPIError(f"Ошибка создания операции: {e}") from e
    
    def check_status(self, operation: Any) -> Dict[str, Any]:
        """
        Проверяет статус операции без блокировки.
        
        Args:
            operation: Объект операции.
        
        Returns:
            Словарь со статусом операции.
        
        Raises:
            Exception: При ошибке проверки статуса.
        """
        try:
            status = operation.get_status()
            return {
                "is_running": status.is_running,
                "is_done": status.is_done,
                "status": str(status)
            }
        except Exception as e:
            logger.error(f"Ошибка при проверке статуса: {e}")
            raise YandexGPTAPIError(f"Ошибка проверки статуса: {e}") from e
    
    def wait_with_polling(
        self,
        operation: Any,
        interval: int = 5,
        timeout: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Ожидает завершения операции с периодическим опросом статуса.
        
        Args:
            operation: Объект операции.
            interval: Интервал между проверками статуса в секундах (по умолчанию 5).
            timeout: Максимальное время ожидания в секундах (None = без ограничений).
        
        Returns:
            Результат операции.
        
        Raises:
            TimeoutError: При превышении таймаута.
            Exception: При ошибке получения результата.
        """
        start_time = time.time()
        logger.info(f"Начало ожидания с опросом (интервал: {interval}с, таймаут: {timeout}с)")
        
        try:
            status = operation.get_status()
            check_count = 0
            
            while status.is_running:
                if timeout and (time.time() - start_time) > timeout:
                    error_msg = f"Превышен таймаут ожидания ({timeout}с)"
                    logger.error(error_msg)
                    raise YandexGPTTimeoutError(error_msg)
                
                time.sleep(interval)
                status = operation.get_status()
                check_count += 1
                
                if check_count % 5 == 0:  # Логируем каждые 5 проверок
                    elapsed = time.time() - start_time
                    logger.info(f"Ожидание... (прошло {elapsed:.1f}с, проверок: {check_count})")
            
            result = operation.get_result()
            elapsed = time.time() - start_time
            logger.info(f"Операция завершена за {elapsed:.1f}с (проверок: {check_count})")
            return result
            
        except YandexGPTTimeoutError:
            raise
        except Exception as e:
            logger.error(f"Ошибка при ожидании результата: {e}")
            raise YandexGPTAPIError(f"Ошибка ожидания результата: {e}") from e
    
    def wait_blocking(
        self,
        operation: Any,
        timeout: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Блокирующее ожидание завершения операции через метод wait().
        
        Args:
            operation: Объект операции.
            timeout: Максимальное время ожидания в секундах (None = без ограничений).
        
        Returns:
            Результат операции.
        
        Raises:
            TimeoutError: При превышении таймаута.
            Exception: При ошибке получения результата.
        """
        logger.info(f"Начало блокирующего ожидания (таймаут: {timeout}с)")
        start_time = time.time()
        
        try:
            if timeout:
                # Для таймаута используем опрос с проверкой времени
                status = operation.get_status()
                while status.is_running:
                    if (time.time() - start_time) > timeout:
                        error_msg = f"Превышен таймаут ожидания ({timeout}с)"
                        logger.error(error_msg)
                        raise YandexGPTTimeoutError(error_msg)
                    time.sleep(1)
                    status = operation.get_status()
                result = operation.get_result()
            else:
                result = operation.wait()
            
            elapsed = time.time() - start_time
            logger.info(f"Операция завершена за {elapsed:.1f}с")
            return result
            
        except YandexGPTTimeoutError:
            raise
        except Exception as e:
            logger.error(f"Ошибка при блокирующем ожидании: {e}")
            raise YandexGPTAPIError(f"Ошибка блокирующего ожидания: {e}") from e
    
    def send_request(
        self,
        messages: List[Dict[str, str]],
        wait_method: str = "polling",
        interval: int = 5,
        timeout: Optional[int] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Отправляет запрос и ожидает результат.
        
        Args:
            messages: Список сообщений в формате [{"role": "system/user", "text": "..."}]
            wait_method: Метод ожидания - "polling" или "blocking" (по умолчанию "polling").
            interval: Интервал между проверками для метода polling (по умолчанию 5).
            timeout: Максимальное время ожидания в секундах (None = без ограничений).
            **kwargs: Дополнительные параметры модели (temperature, max_tokens и т.д.)
        
        Returns:
            Результат операции.
        
        Raises:
            ValueError: При неверном методе ожидания.
            Exception: При ошибке выполнения запроса.
        """
        operation = self.create_operation(messages, **kwargs)
        
        if wait_method == "polling":
            return self.wait_with_polling(operation, interval=interval, timeout=timeout)
        elif wait_method == "blocking":
            return self.wait_blocking(operation, timeout=timeout)
        else:
            raise ValueError(f"Неизвестный метод ожидания: {wait_method}. Используйте 'polling' или 'blocking'")
    
    @staticmethod
    def create_message(role: str, text: str) -> Dict[str, str]:
        """
        Создает сообщение в формате для API.
        
        Args:
            role: Роль отправителя ("system", "user", "assistant").
            text: Текст сообщения.
        
        Returns:
            Словарь с сообщением.
        """
        return {"role": role, "text": text}
    
    @staticmethod
    def create_system_message(text: str) -> Dict[str, str]:
        """Создает системное сообщение."""
        return YandexGPTProcessor.create_message("system", text)
    
    @staticmethod
    def create_user_message(text: str) -> Dict[str, str]:
        """Создает пользовательское сообщение."""
        return YandexGPTProcessor.create_message("user", text)
    
    @staticmethod
    def extract_text(result: Dict[str, Any]) -> str:
        """
        Извлекает текст ответа из результата API.
        
        Args:
            result: Результат от API.
        
        Returns:
            Текст ответа или пустая строка, если не найден.
        """
        try:
            if isinstance(result, dict):
                # Пробуем разные возможные пути к тексту
                if "alternatives" in result and len(result["alternatives"]) > 0:
                    return result["alternatives"][0].get("message", {}).get("text", "")
                if "message" in result:
                    return result["message"].get("text", "")
                if "text" in result:
                    return result["text"]
                # Если это вложенная структура
                for key in ["result", "response", "output"]:
                    if key in result:
                        return YandexGPTProcessor.extract_text(result[key])
            return str(result) if result else ""
        except Exception as e:
            logger.warning(f"Ошибка извлечения текста: {e}")
            return str(result) if result else ""
    
    def process_text(
        self,
        text: str,
        system_prompt: Optional[str] = None,
        wait_method: str = "blocking",
        timeout: Optional[int] = 60,
        **kwargs
    ) -> str:
        """
        Упрощенный метод для обработки текста (удобен для ботов).
        
        Args:
            text: Текст пользователя для обработки.
            system_prompt: Системный промпт (опционально).
            wait_method: Метод ожидания - "polling" или "blocking" (по умолчанию "blocking").
            timeout: Максимальное время ожидания в секундах (по умолчанию 60).
            **kwargs: Дополнительные параметры модели (temperature, max_tokens и т.д.)
        
        Returns:
            Текст ответа от модели.
        
        Raises:
            YandexGPTError: При любой ошибке обработки.
        """
        messages = []
        if system_prompt:
            messages.append(self.create_system_message(system_prompt))
        messages.append(self.create_user_message(text))
        
        try:
            result = self.send_request(
                messages,
                wait_method=wait_method,
                timeout=timeout,
                **kwargs
            )
            return self.extract_text(result)
        except YandexGPTError:
            raise
        except Exception as e:
            raise YandexGPTAPIError(f"Ошибка обработки текста: {e}") from e
    
    def process_simple(
        self,
        user_text: str,
        system_text: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        Самый простой метод для быстрой обработки (для ботов).
        Использует блокирующее ожидание с таймаутом 60 секунд.
        
        Args:
            user_text: Текст пользователя.
            system_text: Системный промпт (опционально).
            **kwargs: Параметры модели (temperature и т.д.)
        
        Returns:
            Текст ответа.
        """
        return self.process_text(
            user_text,
            system_prompt=system_text,
            wait_method="blocking",
            timeout=60,
            **kwargs
        )


def main():
    """Пример использования YandexGPTProcessor."""
    
    messages_1 = [
        {
            "role": "system",
            "text": "Найди ошибки в тексте и исправь их",
        },
        {
            "role": "user",
            "text": """Ламинат подойдет для укладке на кухне или в детской 
комнате – он не боиться влаги и механических повреждений благодаря 
защитному слою из облицованных меламиновых пленок толщиной 0,2 мм и 
обработанным воском замкам.""",
        },
    ]

    messages_2 = [
        {"role": "system", "text": "Найди ошибки в тексте и исправь их"},
        {"role": "user", "text": "Ашипки саме сибя ни исрпвят."},
    ]
    
    try:
        # Инициализация процессора
        processor = YandexGPTProcessor()
        
        # Вариант 1: ожидание с периодическим опросом
        print("\n" + "="*60)
        print("Вариант 1: Ожидание с периодическим опросом")
        print("="*60)
        
        operation_1 = processor.create_operation(messages_1, temperature=0.5)
        result_1 = processor.wait_with_polling(operation_1, interval=5)
        print("\nРезультат:")
        print(result_1)
        
        # Вариант 2: блокирующее ожидание
        print("\n" + "="*60)
        print("Вариант 2: Блокирующее ожидание")
        print("="*60)
        
        operation_2 = processor.create_operation(messages_2)
        result_2 = processor.wait_blocking(operation_2)
        print("\nРезультат:")
        print(result_2)
        
        # Вариант 3: использование send_request (удобный метод)
        print("\n" + "="*60)
        print("Вариант 3: Использование send_request с polling")
        print("="*60)
        
        result_3 = processor.send_request(
            messages_1,
            wait_method="polling",
            interval=5,
            temperature=0.5
        )
        print("\nРезультат:")
        print(result_3)
        
        # Вариант 4: использование send_request с blocking
        print("\n" + "="*60)
        print("Вариант 4: Использование send_request с blocking")
        print("="*60)
        
        result_4 = processor.send_request(
            messages_2,
            wait_method="blocking"
        )
        print("\nРезультат:")
        print(result_4)
        
        # Вариант 5: упрощенный метод process_text (для ботов)
        print("\n" + "="*60)
        print("Вариант 5: Упрощенный метод process_text")
        print("="*60)
        
        result_5 = processor.process_text(
            "Исправь ошибки: Ашипки саме сибя ни исрпвят.",
            system_prompt="Найди ошибки в тексте и исправь их"
        )
        print("\nРезультат:")
        print(result_5)
        
        # Вариант 6: самый простой метод process_simple
        print("\n" + "="*60)
        print("Вариант 6: Самый простой метод process_simple")
        print("="*60)
        
        result_6 = processor.process_simple(
            "Привет! Как дела?",
            system_text="Ты дружелюбный помощник"
        )
        print("\nРезультат:")
        print(result_6)
        
    except YandexGPTConfigError as e:
        logger.error(f"Ошибка конфигурации: {e}")
        print(f"\nОшибка конфигурации: {e}")
        print("Убедитесь, что переменные YANDEX_FOLDER_ID и YANDEX_API_KEY установлены в .env файле")
    except YandexGPTTimeoutError as e:
        logger.error(f"Таймаут: {e}")
        print(f"\nОшибка таймаута: {e}")
    except YandexGPTError as e:
        logger.error(f"Ошибка YandexGPT: {e}")
        print(f"\nОшибка: {e}")
    except Exception as e:
        logger.error(f"Неожиданная ошибка: {e}")
        print(f"\nНеожиданная ошибка: {e}")


if __name__ == "__main__":
    main()

