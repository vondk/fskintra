# -*- coding: utf-8 -*-
'''Kontaktbog: noter mellem forældre og lærere om ét barn.

Siden /contactbook/notes viser de nyeste noter (rod-noter, nyeste
først). Hver rod-note efterfølges af sine svar (div med klassen
'answer') i kronologisk rækkefølge. Kun rod-noter har et id (i
svar-linket .../replynote/<id>); et svar identificeres af rod-notens
id og sin plads i tråden.'''

import collections
import hashlib
import re
import time

from . import config
from . import sbs4
from . import schildren
from . import semail
from . import surllib

SECTION = 'cbk'
# Første gang afsnittet kører, sendes kun noter fra de seneste dage.
# Ældre noter markeres som sendt, så man ikke får hele kontaktbogens
# historik som mails på én gang
FIRST_RUN_DAYS = 14

_REPLY_ID = re.compile(r'/replynote/(\d+)')


def _text(tag):
    return u' '.join(tag.get_text(u' ', strip=True).split()) if tag else u''


def _title(body):
    '''Første ikke-tomme linje i noten, forkortet'''
    for line in body.get_text(u'\n', strip=True).split(u'\n'):
        line = u' '.join(line.replace(u'\xa0', u' ').split())
        line = line.rstrip(u' ,.:')
        if line:
            return line
    return u'(tom note)'


def parseNote(cname, div, rootId, rootTitle, answerNo):
    '''Lav én semail.Message ud fra en div.sk-contactbook-note-container'''
    body = sbs4.find1orFail(div, 'div.sk-contactbook-note')
    body = sbs4.copy(body)
    for e in body.select('.sk-attachments-list'):
        e.extract()
    sbs4.trimSoup(body)

    html = u'<div class="cbk">%s</div>' % sbs4.contents2html(body)
    msg = semail.Message(cname, SECTION, html)

    isAnswer = answerNo > 0
    if isAnswer:
        msg.setTitle(u'Re: ' + rootTitle)
        msg.setMessageID(rootId, 'a%d' % answerNo)
    else:
        msg.setTitle(rootTitle)
        msg.setMessageID(rootId)
    msg.setThread('cbk.%s' % rootId, isRoot=not isAnswer)

    author = div.find('div', 'sk-news-item-author')
    spans = author.find_all('span', recursive=False) if author else []
    if spans:
        msg.setSender(_text(spans[0]))
    if len(spans) >= 3 and 'sk-news-item-for' in (spans[1].get('class') or []):
        recp = re.split(r'\s*(?:,| og )\s*', _text(spans[2]))
        msg.setRecipient([r for r in recp if r])

    date = div.find('div', 'sk-contactbook-note-date')
    if date and _text(date):
        msg.setDateTime(_text(date))

    for a in div.select('.sk-attachments-list a'):
        if a.get('href'):
            msg.addAttachment(a['href'], a.text.strip())

    return msg


def parseNotes(cname, bs):
    '''Alle noter på siden som semail.Message, ældste først'''
    container = bs.find(id='sk-contactbook-notes-content-container') or bs
    threads = []  # [(rodnote, [svar, ...]), ...] nyeste tråd først
    for div in container.select('div.sk-contactbook-note-container'):
        if 'answer' in (div.get('class') or []):
            if not threads:
                config.clog(cname, u'Kontaktbog: svar uden note - '
                            u'springer over', 1)
                continue
            threads[-1][1].append(div)
        else:
            threads.append((div, []))

    msgs = []
    for root, answers in threads[::-1]:
        link = root.find('a', href=_REPLY_ID)
        if link:
            rootId = _REPLY_ID.search(link['href']).group(1)
        else:
            # Noter uden svar-knap (fx lukkede) har intet id. Brug en
            # hash af forfatter, dato og tekst - stabil så længe noten
            # ikke ændres
            key = _text(root.find('div', 'sk-contactbook-note-info')) + \
                _text(root.find('div', 'sk-contactbook-note'))
            rootId = 'h' + hashlib.md5(
                key.encode('utf-8')).hexdigest()[:12]

        body = root.find('div', 'sk-contactbook-note')
        rootTitle = u'Kontaktbog: ' + (_title(body) if body else u'note')
        if len(rootTitle) > 60:
            rootTitle = rootTitle[:60].rsplit(u' ', 1)[0] + u'...'

        msgs.append(parseNote(cname, root, rootId, rootTitle, 0))
        for i, ans in enumerate(answers, 1):
            msgs.append(parseNote(cname, ans, rootId, rootTitle, i))
    return msgs


def getMsgsForChild(cname):
    url = schildren.getChildURL(cname, '/contactbook/notes')
    config.clog(cname, u'Kigger efter nye noter i kontaktbogen %s' % url)
    bs = surllib.skoleGetURL(url, asSoup=True, noCache=True)
    return parseNotes(cname, bs)


def isFirstRun():
    return not semail.hasSentMessage(tp=SECTION, seen=False)


@config.Section(SECTION)
def skoleContactBook(cnames):
    'Kontaktbog'
    firstRun = isFirstRun()
    cutoff = time.strftime(
        '%Y-%m-%d', time.localtime(time.time() - FIRST_RUN_DAYS * 86400))

    msgs = collections.OrderedDict()
    for cname in cnames:
        for msg in getMsgsForChild(cname):
            if msg.hasBeenSent():
                continue
            mid = msg.getLongMessageID()
            if mid in msgs:
                msgs[mid].addChild(cname)
            else:
                msgs[mid] = msg

    for mid, msg in msgs.items():
        cname = ','.join(msg.mp['children'])
        if firstRun and msg.mp['date'] < cutoff:
            config.clog(cname, u'Første kørsel: markerer gammel note som '
                        u'set: %s' % msg.mp['title'], 2)
            msg.store()
            continue
        config.clog(cname, u'Ny note i kontaktbogen: %s' % msg.mp['title'])
        msg.maybeSend()
