# -*- coding: utf-8 -*-
import time

from skoleintra import pgContactBook, sbs4, semail

CHILD = u'Alma 5C'


def note(author, date, text, replyId=None, recipients=None, answer=False):
    to = u''
    if recipients:
        to = (u'<span class="sk-news-item-for"> til </span>'
              u'<span> %s </span>' % recipients)
    action = u''
    if replyId:
        action = (u'<a href="/parent/1/Alma/contactbook/notes/replynote/%s" '
                  u'class="ccl-button" title="Svar"></a>' % replyId)
    return u'''
<input name="__RequestVerificationToken" type="hidden" value="x" />
<div class="sk-contactbook-note-container %s">
 <div class="sk-contactbook-note-header">
  <div class="sk-contactbook-note-profileimage-container">
   <span class="sk-profile-image-icon ">XX</span>
  </div>
  <div class="sk-contactbook-note-info">
   <div>
    <div class="sk-news-item-author" data-clientlogic-settings-recipientslist="{}">
     <span>%s</span> %s
    </div>
   </div>
   <div class="sk-contactbook-note-date"> %s </div>
  </div>
  <div class="sk-contactbook-note-actions"> %s </div>
 </div>
 <div class="sk-contactbook-note"> %s </div>
</div>''' % (u'answer ' if answer else u'', author, to, date, action, text)


def page(*notes):
    return sbs4.beautify(
        u'<html><body><div id="sk-contactbook-notes-content-container">%s'
        u'</div></body></html>' % u''.join(notes))


NOTES = [
    note(u'Forælder A', u'26. nov. 2026',
         u'<p>Hej alle</p><p>Alma er syg i dag.&nbsp;</p>', 64638,
         u'Lærer X, Lærer Y og Lærer Z'),
    note(u'Forælder B', u'5. nov. 2026', u'<p>Godmorgen</p>', 63860,
         u'Lærer X'),
    note(u'Lærer X', u'5. nov. 2026', u'<p>Tak for beskeden</p>',
         answer=True),
    note(u'Lærer Y', u'6. nov. 2026', u'<p>Det er fint</p>', answer=True),
]


def test_noter_og_svar_ældste_først():
    msgs = pgContactBook.parseNotes(CHILD, page(*NOTES))
    assert [m.mp['mid'] for m in msgs] == [
        '63860', '63860--a1', '63860--a2', '64638']
    root, a1, a2, nyeste = msgs
    assert root.mp['title'] == u'Kontaktbog: Godmorgen'
    assert a1.mp['title'] == u'Re: Kontaktbog: Godmorgen'
    assert a1.mp['sender'] == u'Lærer X'
    assert a1.mp['recipient'] is None
    assert a2.mp['date'] == '2026-11-06'
    assert nyeste.mp['sender'] == u'Forælder A'
    assert nyeste.mp['recipient'] == u'Lærer X, Lærer Y og Lærer Z'
    assert nyeste.mp['title'] == u'Kontaktbog: Hej alle'
    assert u'Alma er syg i dag' in nyeste.mp['html']


def test_svar_samles_i_samme_mailtråd():
    root, a1, _, _ = pgContactBook.parseNotes(CHILD, page(*NOTES))
    rootId, _ = root.threadHeaders()
    _, ref = a1.threadHeaders()
    assert ref == rootId


def test_nyt_svar_ændrer_ikke_tidligere_noter():
    før = pgContactBook.parseNotes(CHILD, page(*NOTES[:3]))
    efter = pgContactBook.parseNotes(CHILD, page(*NOTES))
    ids = set(m.getMessageID() for m in efter)
    assert all(m.getMessageID() in ids for m in før)
    assert len(efter) == len(før) + 1


def test_note_uden_svarknap_får_stabilt_id():
    n = note(u'Lærer X', u'1. dec. 2026', u'<p>Lukket</p>')
    a, = pgContactBook.parseNotes(CHILD, page(n))
    b, = pgContactBook.parseNotes(CHILD, page(n))
    assert a.mp['mid'].startswith('h') and a.mp['mid'] == b.mp['mid']


def test_første_kørsel_sender_kun_nye(options, monkeypatch):
    nye = note(u'Lærer X', time.strftime('%d. %b. %Y'), u'<p>Ny</p>', 99)
    bs = page(nye, *NOTES)
    # Fixturens noter er fra nov. 2026 - alle 'gamle' ved 3 dages grænse
    monkeypatch.setattr(pgContactBook, 'FIRST_RUN_DAYS', 3)
    monkeypatch.setattr(pgContactBook, 'getMsgsForChild',
                        lambda c: pgContactBook.parseNotes(c, bs))
    sendt = []
    monkeypatch.setattr(semail.Message, 'send',
                        lambda self: (sendt.append(self.mp['mid']),
                                      self.store()))

    assert pgContactBook.isFirstRun()
    pgContactBook.skoleContactBook.f([CHILD])
    assert sendt == ['99']
    assert not pgContactBook.isFirstRun()

    # Anden kørsel: intet nyt
    pgContactBook.skoleContactBook.f([CHILD])
    assert sendt == ['99']
