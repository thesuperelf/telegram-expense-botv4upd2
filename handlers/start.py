import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from handlers.support import send_main_menu
from services.user_service import bootstrap_user_context

router = Router()
logger = logging.getLogger(__name__)


@router.message(Command("start"))
async def cmd_start(message: Message, session: AsyncSession) -> None:
    context = await bootstrap_user_context(session, message.from_user.id)
    if context.changed:
        await session.commit()

    logger.info("Start command received: user_id=%s", message.from_user.id)
    await send_main_menu(
        message,
        context,
        note=(
            "Привет! Я бот для учета личных и общих расходов.\n"
            "У каждого пользователя есть личное пространство, а общие пространства можно делить с другими людьми."
        ),
    )


@router.message(Command("help"))
@router.message(lambda message: (message.text or "").strip() == "Помощь")
async def cmd_help(message: Message, session: AsyncSession) -> None:
    context = await bootstrap_user_context(session, message.from_user.id)
    if context.changed:
        await session.commit()

    logger.info("Help requested: user_id=%s", message.from_user.id)
    await send_main_menu(
        message,
        context,
        note=(
            "Доступные действия:\n"
            "• Добавить расход — пошаговое добавление траты в активное пространство\n"
            "• Статистика — статистика по активному пространству с фильтрами по участникам\n"
            "• Сравнить периоды — сравнение периодов внутри активного пространства\n"
            "• Категории — категории активного пространства\n"
            "• Последние расходы — последние расходы активного пространства\n"
            "• Удалить расход — удаление расхода по ID\n"
            "• Пространства — личное пространство, общие пространства, приглашения и переключение\n\n"
            "Во всех многошаговых сценариях доступны кнопки «Назад» и «Отмена»."
        ),
    )
