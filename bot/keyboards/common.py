from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from bot.utils.i18n import tr

def button(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)

def markup(*rows):
    return InlineKeyboardMarkup(inline_keyboard=list(rows))

def language_keyboard():
    return markup(*[[button(label, 'lang:'+code)] for label, code in [('🇷🇺 Русский','ru'),('🇬🇧 English','en'),('🇺🇦 Українська','uk')]])

def menu_keyboard(lang):
    def b(key): return button(tr(lang,key),'v2:'+key)
    return markup([button(tr(lang,'link_btn'),'menu:link'),b('share')], [b('inbox'),b('archive')], [b('profile'),b('settings')], [b('theme'),b('qr')], [button(tr(lang,'v4_more'),'u4:home')], [b('safety'),button(tr(lang,'language_btn'),'menu:language')], [button(tr(lang,'help_btn'),'menu:help'),button(tr(lang,'about_btn'),'menu:about')])

def back_keyboard(lang):
    return markup([button(tr(lang,'back_btn'),'menu:home')])

def consent_keyboard(lang='en'):
    return markup([button(tr(lang,'yes'),'consent:yes'),button(tr(lang,'no'),'consent:no')], [button(tr(lang,'language_btn'),'menu:language')])

def recipient_keyboard(log_id, lang='en'):
    return markup([button(tr(lang,'reply_btn'),f'reply:{log_id}')], [button(tr(lang,'react'),f'v2:react:{log_id}'),button(tr(lang,'archive_it'),f'v2:archive_it:{log_id}')], [button(tr(lang,'report'),f'v2:report:{log_id}'),button(tr(lang,'block'),f'v2:block:{log_id}')], [button('⭐',f'u4:favorite:{log_id}'),button('📌',f'u4:pin:{log_id}')])

def admin_keyboard(user_id):
    return markup([button('Ban',f'adminban:{user_id}'),button('Unban',f'adminunban:{user_id}')])


def compose_keyboard(lang):
    labels={'ru':('📝 Черновик','⏰ Отложить','📊 Опрос'),'en':('📝 Draft','⏰ Schedule','📊 Poll'),'uk':('📝 Чернетка','⏰ Відкласти','📊 Опитування')}
    return markup([button(label,'u4:compose:'+action) for label,action in zip(labels.get(lang,labels['en']),('draft','schedule','poll'))],[button(tr(lang,'back_btn'),'menu:home')])
