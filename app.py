from flask import Flask, render_template, redirect, url_for, flash, request, session
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Length, EqualTo
from flask_socketio import SocketIO, join_room, leave_room, emit
import redis
import os
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_secret_key_here'

# Redis setup
redis_url = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
r = redis.StrictRedis.from_url(redis_url, decode_responses=True)

# Flask-Login setup
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Flask-SocketIO setup
socketio = SocketIO(app, async_mode='eventlet', message_queue=redis_url, manage_session=False)

# In-memory user store for demo (replace with DB for production)
users = {}

class User(UserMixin):
    def __init__(self, id, username, password_hash):
        self.id = id
        self.username = username
        self.password_hash = password_hash
    def get_id(self):
        return str(self.id)

@login_manager.user_loader
def load_user(user_id):
    user = users.get(user_id)
    if user:
        return User(user_id, user['username'], user['password_hash'])
    return None

class RegistrationForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=150)])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Register')

class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegistrationForm()
    if form.validate_on_submit():
        for user in users.values():
            if user['username'] == form.username.data:
                flash('Username already exists.', 'danger')
                return render_template('register.html', form=form)
        user_id = str(len(users) + 1)
        users[user_id] = {
            'username': form.username.data,
            'password_hash': generate_password_hash(form.password.data)
        }
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html', form=form)

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        for user_id, user in users.items():
            if user['username'] == form.username.data and check_password_hash(user['password_hash'], form.password.data):
                login_user(User(user_id, user['username'], user['password_hash']))
                flash('Logged in successfully!', 'success')
                return redirect(url_for('chat'))
        flash('Login failed. Check username and password.', 'danger')
    return render_template('login.html', form=form)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/', methods=['GET', 'POST'])
@login_required
def chat():
    if request.method == 'POST':
        room = request.form.get('room')
        session['room'] = room
        return redirect(url_for('room', room=room))
    return render_template('chat.html')

@app.route('/room/<room>')
@login_required
def room(room):
    # Load last 50 messages from Redis
    messages = r.lrange(f'chat:{room}', -50, -1)
    return render_template('room.html', room=room, messages=messages)

@socketio.on('join')
def handle_join(data):
    room = data['room']
    join_room(room)
    emit('status', {'msg': f"{current_user.username} has joined the room."}, room=room)

@socketio.on('leave')
def handle_leave(data):
    room = data['room']
    leave_room(room)
    emit('status', {'msg': f"{current_user.username} has left the room."}, room=room)

@socketio.on('send_message')
def handle_send_message(data):
    room = data['room']
    msg = data['msg']
    full_msg = f"{current_user.username}: {msg}"
    # Store in Redis
    r.rpush(f'chat:{room}', full_msg)
    # Limit history to 100 messages
    r.ltrim(f'chat:{room}', -100, -1)
    emit('message', {'msg': full_msg}, room=room)

if __name__ == '__main__':
    socketio.run(app, debug=True)
