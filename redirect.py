"""Yo'naltirish rejimi (2026-12-11): bu bot @melorestrellobot ichiga ko'chdi.

Railway'da `REDIRECT_TO=melorestrellobot` qo'yilsa main.py hech narsani ishga tushirmaydi
(baza, job, eslatma, jarima, Mini App API) — faqat shu: shaxsiy chatda kim yozsa, yangi botga
havola bilan javob; guruhlarda jim. Eski menyu tugmasi (Mini App) ochilsa — shu domen yangi botni
ochadigan sahifa beradi. Ikki bot bir xil ishni qilmasin (jarima 2 marta) — shuning uchun.
O'zgaruvchi qo'yilmasa bot odatdagidek ishlaydi. Checklist va Vazifa repolarida bir xil fayl.
"""

import html
import os

from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import (BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats,
                           BotCommandScopeDefault, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, MenuButtonDefault, Message)
from aiohttp import web

TARGET = os.getenv("REDIRECT_TO", "").strip().lstrip("@")


def reply_text(target: str) -> str:
    return (f"Bu bot endi ishlamaydi. Checklist savollari, vazifalar va ball endi @{target} da.\n"
            f"Shu botni oching va /start bosing.")


def keyboard(target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"@{target} ni ochish", url=f"https://t.me/{target}")]])


def build_router(target: str) -> Router:
    router = Router()

    @router.message(F.chat.type == "private")
    async def on_private(message: Message) -> None:
        await message.answer(reply_text(target), reply_markup=keyboard(target))

    @router.callback_query()
    async def on_button(call: CallbackQuery) -> None:
        await call.answer(f"Bu bot endi ishlamaydi — @{target} ni oching.", show_alert=True)

    return router


def page(target: str) -> str:
    t = html.escape(target)
    return ("<!doctype html><html lang=uz><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<script src='https://telegram.org/js/telegram-web-app.js'></script>"
            "<body style='font:17px/1.5 system-ui,sans-serif;text-align:center;padding:48px 20px'>"
            f"<p>Bu bo'lim endi <b>@{t}</b> botida.</p>"
            f"<p><a href='https://t.me/{t}'>@{t} ni ochish</a></p>"
            f"<script>try{{Telegram.WebApp.openTelegramLink('https://t.me/{t}');Telegram.WebApp.close()}}catch(e){{}}</script>")


def build_web(target: str) -> web.Application:
    async def any_path(request: web.Request) -> web.Response:
        if request.method == "GET":
            return web.Response(text=page(target), content_type="text/html", headers={"Cache-Control": "no-cache"})
        return web.json_response({"error": "moved", "to": f"@{target}"}, status=410)

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", any_path)
    return app


async def run(bot: Bot, port: int) -> None:
    # Eski buyruqlar ro'yxati va umumiy Mini App tugmasi olib tashlanadi; xodimga alohida
    # qo'yilgan tugmalar qoladi, lekin ular shu yerdagi sahifani ochadi (yangi botga o'tkazadi).
    for scope in (BotCommandScopeDefault(), BotCommandScopeAllPrivateChats(), BotCommandScopeAllGroupChats()):
        await bot.delete_my_commands(scope=scope)
    await bot.set_chat_menu_button(menu_button=MenuButtonDefault())

    runner = web.AppRunner(build_web(TARGET))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()

    dp = Dispatcher()
    dp.include_router(build_router(TARGET))
    await dp.start_polling(bot)
